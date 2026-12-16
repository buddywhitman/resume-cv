#!/usr/bin/env python3
"""Pre-compilation build step for Employed by Guaq AI blog infrastructure.

Parses Markdown files in scraper/content/blogs/*.md, validates their YAML frontmatter
against scraper/schemas/blog_post.schema.json, converts Markdown to semantic HTML with
slugified anchor IDs and ToC metadata, and emits scraper/blog_data.py.

Zero third-party pip dependencies: uses Python standard library only (re, json, html,
urllib, pathlib, datetime, email.utils).
"""
import email.utils
import html
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent.parent.parent
SCRAPER_DIR = REPO_ROOT / "scraper"
BLOGS_DIR = SCRAPER_DIR / "content" / "blogs"
SCHEMA_FILE = SCRAPER_DIR / "schemas" / "blog_post.schema.json"
OUTPUT_FILE = SCRAPER_DIR / "blog_data.py"

PUBLIC_BASE_URL = "https://jobs.guaqai.me"


def parse_yaml_frontmatter(text: str) -> tuple[dict, str]:
    """Extract and parse YAML frontmatter and return (metadata_dict, markdown_body)."""
    text = text.lstrip()
    if not text.startswith("---"):
        return {}, text

    parts = text.split("---", 2)
    if len(parts) < 3:
        return {}, text

    yaml_text = parts[1].strip()
    body = parts[2].lstrip()

    # Simple, robust YAML parser for standard blog frontmatter
    # Supports keys, values (strings, numbers, booleans), lists (- val), and nested objects
    meta = {}
    lines = yaml_text.splitlines()
    i = 0
    n = len(lines)

    def parse_scalar(val: str):
        val = val.strip()
        if not val:
            return ""
        if (val.startswith('"') and val.endswith('"')) or (val.startswith("'") and val.endswith("'")):
            return val[1:-1]
        if val.lower() == "true":
            return True
        if val.lower() == "false":
            return False
        if val.lower() in ("null", "none"):
            return None
        if val.isdigit():
            return int(val)
        try:
            return float(val)
        except ValueError:
            return val

    while i < n:
        line = lines[i]
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            i += 1
            continue

        indent = len(line) - len(line.lstrip())
        if indent == 0 and ":" in stripped:
            key, _, val = stripped.partition(":")
            key = key.strip()
            val = val.strip()

            if val:
                meta[key] = parse_scalar(val)
                i += 1
            else:
                # Nested block or list
                i += 1
                items = []
                mapping = {}
                is_list = False
                is_map = False

                while i < n:
                    sub_line = lines[i]
                    sub_stripped = sub_line.strip()
                    if not sub_stripped or sub_stripped.startswith("#"):
                        i += 1
                        continue

                    sub_indent = len(sub_line) - len(sub_line.lstrip())
                    if sub_indent <= indent:
                        break

                    if sub_stripped.startswith("- "):
                        is_list = True
                        item_val = sub_stripped[2:].strip()
                        if ":" in item_val:
                            # Object in list
                            obj = {}
                            k1, _, v1 = item_val.partition(":")
                            obj[k1.strip()] = parse_scalar(v1.strip())
                            item_indent = sub_indent
                            i += 1
                            while i < n:
                                next_line = lines[i]
                                next_stripped = next_line.strip()
                                if not next_stripped or next_stripped.startswith("#"):
                                    i += 1
                                    continue
                                next_indent = len(next_line) - len(next_line.lstrip())
                                if next_indent <= item_indent:
                                    break
                                if ":" in next_stripped and not next_stripped.startswith("- "):
                                    nk, _, nv = next_stripped.partition(":")
                                    obj[nk.strip()] = parse_scalar(nv.strip())
                                    i += 1
                                else:
                                    break
                            items.append(obj)
                            continue
                        else:
                            items.append(parse_scalar(item_val))
                            i += 1
                            continue
                    elif ":" in sub_stripped:
                        is_map = True
                        k2, _, v2 = sub_stripped.partition(":")
                        mapping[k2.strip()] = parse_scalar(v2.strip())
                        i += 1
                        continue
                    else:
                        i += 1

                if is_list:
                    meta[key] = items
                elif is_map:
                    meta[key] = mapping
                else:
                    meta[key] = None
        else:
            i += 1

    return meta, body


def slugify(text: str) -> str:
    """Convert a title/heading into a clean URL anchor slug."""
    text = text.lower()
    text = re.sub(r"[^a-z0-9\s-]", "", text)
    text = re.sub(r"[\s_-]+", "-", text).strip("-")
    return text or "section"


SEO_TITLE_MAX = 60
SEO_DESC_MIN, SEO_DESC_MAX = 25, 160


def validate_frontmatter(meta: dict, filename: str) -> None:
    """Strictly validate frontmatter according to blog_post.schema.json rules."""
    required = ["title", "slug", "description", "published_at", "author", "tags", "category"]
    for field in required:
        if field not in meta or meta[field] in (None, ""):
            raise ValueError(f"[{filename}] Missing required frontmatter field: '{field}'")

    # Title length <= 90
    if not isinstance(meta["title"], str) or len(meta["title"]) > 90:
        raise ValueError(f"[{filename}] 'title' must be string with length <= 90 (got {len(meta['title'])})")

    # Slug pattern ^[a-z0-9]+(?:-[a-z0-9]+)*$
    if not isinstance(meta["slug"], str) or not re.match(r"^[a-z0-9]+(?:-[a-z0-9]+)*$", meta["slug"]):
        raise ValueError(f"[{filename}] 'slug' must be kebab-case (got '{meta.get('slug')}')")

    # Description length 50..200
    desc_len = len(meta.get("description", ""))
    if not (50 <= desc_len <= 200):
        raise ValueError(f"[{filename}] 'description' length must be between 50 and 200 chars (got {desc_len})")

    # What search engines show. Bing Webmaster flagged long <title> and meta descriptions
    # (2026-10-13): keep the <title> text at 60 characters or fewer and the meta description
    # at 25-160. The page heading can stay long: give the post a short `seo_title` (and an
    # `seo_description`) in its frontmatter instead of shortening the headline.
    meta_title = meta.get("seo_title") or meta["title"]
    if len(meta_title) > SEO_TITLE_MAX:
        raise ValueError(f"[{filename}] the title search engines show is {len(meta_title)} chars "
                         f"(max {SEO_TITLE_MAX}): add a shorter 'seo_title'")
    meta_desc = meta.get("seo_description") or meta["description"]
    if not (SEO_DESC_MIN <= len(meta_desc) <= SEO_DESC_MAX):
        raise ValueError(f"[{filename}] the meta description is {len(meta_desc)} chars (needs "
                         f"{SEO_DESC_MIN}-{SEO_DESC_MAX}): add an 'seo_description'")

    # Author required name and role
    author = meta.get("author")
    if not isinstance(author, dict) or not author.get("name") or not author.get("role"):
        raise ValueError(f"[{filename}] 'author' must be object with non-empty 'name' and 'role'")

    # Category enum
    valid_categories = {"Engineering & ATS", "Market Intelligence", "Career & Hiring", "Data Reports"}
    if meta.get("category") not in valid_categories:
        raise ValueError(f"[{filename}] 'category' must be one of {valid_categories} (got '{meta.get('category')}')")

    # Tags minItems 1, pattern ^[a-z0-9-]+$
    tags = meta.get("tags")
    if not isinstance(tags, list) or len(tags) < 1:
        raise ValueError(f"[{filename}] 'tags' must be a non-empty array of strings")
    for tag in tags:
        if not isinstance(tag, str) or not re.match(r"^[a-z0-9-]+$", tag):
            raise ValueError(f"[{filename}] invalid tag '{tag}' (must match ^[a-z0-9-]+$)")

    # FAQs validation if present
    if "faqs" in meta and meta["faqs"] is not None:
        if not isinstance(meta["faqs"], list):
            raise ValueError(f"[{filename}] 'faqs' must be an array of objects")
        for item in meta["faqs"]:
            if not isinstance(item, dict) or "question" not in item or "answer" not in item:
                raise ValueError(f"[{filename}] each faq item must contain 'question' and 'answer'")

    # Cross links validation if present
    if "cross_links" in meta and meta["cross_links"] is not None:
        if not isinstance(meta["cross_links"], list):
            raise ValueError(f"[{filename}] 'cross_links' must be an array of objects")
        for item in meta["cross_links"]:
            if not isinstance(item, dict) or "label" not in item or "url" not in item:
                raise ValueError(f"[{filename}] each cross_link item must contain 'label' and 'url'")


def inline_format(text: str) -> str:
    """Format inline markdown elements: links, bold, italic, code."""
    # First escape HTML
    text = html.escape(text)

    # Inline code `code` (protect from further formatting)
    code_tokens = []
    def save_code(m):
        code_tokens.append(f"<code>{m.group(1)}</code>")
        return f"\x00CODE_{len(code_tokens)-1}\x00"

    text = re.sub(r"`([^`]+)`", save_code, text)

    # Images: ![alt](url)
    text = re.sub(r"!\[([^\]]*)\]\(([^)]+)\)", r'<img src="\2" alt="\1" loading="lazy">', text)

    # Links: [text](url)
    text = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", r'<a href="\2">\1</a>', text)

    # Bold: **bold** or __bold__
    text = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", text)
    text = re.sub(r"__([^_]+)__", r"<strong>\1</strong>", text)

    # Italic: *italic* or _italic_
    text = re.sub(r"\*([^*]+)\*", r"<em>\1</em>", text)
    text = re.sub(r"(?<!\w)_([^_]+)_(?!\w)", r"<em>\1</em>", text)

    # Restore code tokens
    for idx, token in enumerate(code_tokens):
        text = text.replace(f"\x00CODE_{idx}\x00", token)

    return text


def compile_markdown_to_html(markdown_body: str) -> tuple[str, list[dict], int]:
    """Compile Markdown text into semantic HTML, extracting ToC and word count.

    Returns (html_content, toc_list, word_count).
    """
    lines = markdown_body.splitlines()
    html_parts = []
    toc = []
    seen_ids = set()

    # Calculate word count (rough prose word count)
    prose_text = re.sub(r"```.*?```", " ", markdown_body, flags=re.S)
    prose_text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", prose_text)
    prose_text = re.sub(r"[#*_`>|-]", " ", prose_text)
    words = [w for w in prose_text.split() if w]
    word_count = len(words)

    i = 0
    n = len(lines)

    while i < n:
        line = lines[i]
        stripped = line.strip()

        if not stripped:
            i += 1
            continue

        # Horizontal Rule
        if re.match(r"^---+$", stripped) or re.match(r"^\*\*\*+$", stripped):
            html_parts.append("<hr>")
            i += 1
            continue

        # Code Block
        if stripped.startswith("```"):
            lang = stripped[3:].strip()
            code_lines = []
            i += 1
            while i < n and not lines[i].strip().startswith("```"):
                code_lines.append(lines[i])
                i += 1
            if i < n:
                i += 1  # Skip closing fence

            code_raw = "\n".join(code_lines)
            code_escaped = html.escape(code_raw)
            lang_label = html.escape(lang) if lang else "text"
            html_parts.append(
                f'<div class="code-block">'
                f'<div class="code-header"><span class="code-lang">{lang_label}</span>'
                f'<button class="copy-code-btn" type="button" aria-label="Copy code">Copy</button></div>'
                f'<pre tabindex="0"><code class="language-{lang_label}">{code_escaped}</code></pre>'
                f'</div>'
            )
            continue

        # Headings (#, ##, ###, ####)
        m_head = re.match(r"^(#{1,6})\s+(.*)$", stripped)
        if m_head:
            level = len(m_head.group(1))
            heading_text = m_head.group(2).strip()
            base_slug = slugify(heading_text)
            heading_id = base_slug
            dedupe_idx = 2
            while heading_id in seen_ids:
                heading_id = f"{base_slug}-{dedupe_idx}"
                dedupe_idx += 1
            seen_ids.add(heading_id)

            if level in (2, 3):
                toc.append({
                    "id": heading_id,
                    "text": heading_text,
                    "level": level,
                })

            formatted_title = inline_format(heading_text)
            html_parts.append(
                f'<h{level} id="{heading_id}" class="blog-heading">'
                f'<a href="#{heading_id}" class="heading-anchor" aria-hidden="true">#</a> '
                f'{formatted_title}'
                f'</h{level}>'
            )
            i += 1
            continue

        # Callouts & Blockquotes
        if stripped.startswith(">"):
            # Check for GitHub style callouts: > [!NOTE], > [!TIP], > [!WARNING], > [!IMPORTANT], > [!CAUTION]
            first_line = stripped[1:].strip()
            callout_m = re.match(r"^\[!(NOTE|TIP|WARNING|IMPORTANT|CAUTION)\]", first_line, re.IGNORECASE)

            quote_lines = []
            while i < n and lines[i].strip().startswith(">"):
                quote_lines.append(lines[i].strip()[1:].strip())
                i += 1

            if callout_m:
                callout_type = callout_m.group(1).lower()
                # Remove header line from quote_lines
                rest_lines = quote_lines[1:] if len(quote_lines) > 1 else []
                callout_body = "<br>".join(inline_format(l) for l in rest_lines if l)

                icons = {
                    "note": "ℹ️",
                    "tip": "💡",
                    "warning": "⚠️",
                    "important": "⚡",
                    "caution": "🛑",
                }
                icon = icons.get(callout_type, "ℹ️")
                title = callout_type.capitalize()

                html_parts.append(
                    f'<div class="callout callout-{callout_type}">'
                    f'<div class="callout-header"><span class="callout-icon">{icon}</span> <strong>{title}</strong></div>'
                    f'<div class="callout-content"><p>{callout_body}</p></div>'
                    f'</div>'
                )
            else:
                body_content = "<br>".join(inline_format(l) for l in quote_lines if l)
                html_parts.append(f'<blockquote><p>{body_content}</p></blockquote>')
            continue

        # Tables (| col | col |)
        if stripped.startswith("|") and stripped.endswith("|"):
            table_lines = []
            while i < n and lines[i].strip().startswith("|") and lines[i].strip().endswith("|"):
                table_lines.append(lines[i].strip())
                i += 1

            if len(table_lines) >= 2 and re.match(r"^\|(\s*:?-+:?\s*\|)+$", table_lines[1]):
                # Parse header
                headers = [c.strip() for c in table_lines[0].strip("|").split("|")]
                rows = []
                for row_line in table_lines[2:]:
                    cols = [c.strip() for c in row_line.strip("|").split("|")]
                    rows.append(cols)

                th_cells = "".join(f"<th>{inline_format(h)}</th>" for h in headers)
                tr_rows = []
                for row in rows:
                    td_cells = "".join(f"<td>{inline_format(c)}</td>" for c in row)
                    tr_rows.append(f"<tr>{td_cells}</tr>")

                html_parts.append(
                    f'<div class="table-wrap"><table class="reftable">'
                    f'<thead><tr>{th_cells}</tr></thead>'
                    f'<tbody>{"".join(tr_rows)}</tbody>'
                    f'</table></div>'
                )
                continue

        # Lists (- item, * item, 1. item)
        m_ul = re.match(r"^[-*]\s+(.*)$", stripped)
        m_ol = re.match(r"^\d+\.\s+(.*)$", stripped)
        if m_ul or m_ol:
            is_ordered = bool(m_ol)
            tag = "ol" if is_ordered else "ul"
            items = []

            while i < n:
                l_strip = lines[i].strip()
                if not l_strip:
                    # check if next line continues the list
                    if i + 1 < n and (re.match(r"^[-*]\s+", lines[i+1].strip()) or re.match(r"^\d+\.\s+", lines[i+1].strip())):
                        i += 1
                        continue
                    break

                if is_ordered:
                    m_item = re.match(r"^\d+\.\s+(.*)$", l_strip)
                else:
                    m_item = re.match(r"^[-*]\s+(.*)$", l_strip)

                if m_item:
                    items.append(inline_format(m_item.group(1).strip()))
                    i += 1
                else:
                    break

            list_html = "".join(f"<li>{it}</li>" for it in items)
            html_parts.append(f"<{tag}>{list_html}</{tag}>")
            continue

        # Standard Paragraph
        para_lines = [stripped]
        i += 1
        while i < n:
            next_line = lines[i].strip()
            if not next_line:
                break
            if next_line.startswith(("#", "```", ">", "|", "- ", "* ", "---", "***")) or re.match(r"^\d+\.\s+", next_line):
                break
            para_lines.append(next_line)
            i += 1

        p_text = " ".join(para_lines)
        html_parts.append(f"<p>{inline_format(p_text)}</p>")

    return "\n".join(html_parts), toc, word_count


def generate_rss_feed(posts: list[dict], build_dt: datetime) -> str:
    """Generate RSS 2.0 / Atom syndicated XML feed."""
    build_rfc822 = email.utils.format_datetime(build_dt)

    items = []
    for p in posts:
        pub_dt = datetime.fromisoformat(p["published_at"].replace("Z", "+00:00"))
        pub_rfc822 = email.utils.format_datetime(pub_dt)
        post_url = f"{PUBLIC_BASE_URL}/blogs/{p['slug']}"
        items.append(f"""    <item>
      <title>{html.escape(p['title'])}</title>
      <link>{post_url}</link>
      <guid isPermaLink="true">{post_url}</guid>
      <pubDate>{pub_rfc822}</pubDate>
      <category>{html.escape(p['category'])}</category>
      <description>{html.escape(p['description'])}</description>
      <content:encoded><![CDATA[{p['html']}]]></content:encoded>
    </item>""")

    joined_items = "\n".join(items)
    feed_xml = f"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom" xmlns:content="http://purl.org/rss/1.0/modules/content/">
  <channel>
    <title>Employed by Guaq AI - Engineering &amp; Labor Market Intelligence</title>
    <link>{PUBLIC_BASE_URL}/blogs</link>
    <description>Empirical analysis, ATS engineering audits, and tech hiring reports from Employed by Guaq AI.</description>
    <language>en</language>
    <lastBuildDate>{build_rfc822}</lastBuildDate>
    <atom:link href="{PUBLIC_BASE_URL}/blogs/feed.xml" rel="self" type="application/rss+xml" />
    <atom:link href="https://pubsubhubbub.appspot.com/" rel="hub" />
{joined_items}
  </channel>
</rss>
"""
    return feed_xml


def _live_slugs(output_file: Path) -> set:
    """Slugs already published in the committed blog_data.py. A post that is live stays live
    even if its published_at is later than the build clock (it was published by hand)."""
    try:
        m = re.search(r"^BLOG_SLUGS = (\(.*?\))$", output_file.read_text(encoding="utf-8"), re.M)
        return set(eval(m.group(1), {"__builtins__": {}})) if m else set()
    except Exception:
        return set()


def compile_all_blogs(blogs_dir: Path = BLOGS_DIR, as_of: "str | None" = None,
                      live_slugs: "set | None" = None) -> str:
    """Compile all blog posts in blogs_dir and return the Python source code string.

    Scheduling: a post whose published_at is later than `as_of` (default: now, UTC) is
    withheld from the output - routes, sitemap, feed and index all read this module, so a
    withheld post does not exist publicly. The scheduled-publish workflow rebuilds daily and
    a post appears on the first build after its published_at. `as_of` is recorded as
    BLOG_AS_OF so the committed file recompiles verbatim.
    """
    if as_of is None:
        as_of = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    as_of_dt = datetime.fromisoformat(as_of.replace("Z", "+00:00"))
    if live_slugs is None:
        live_slugs = _live_slugs(OUTPUT_FILE)
    scheduled = []
    if not blogs_dir.exists():
        raise FileNotFoundError(f"Blogs directory not found: {blogs_dir}")

    files = sorted(blogs_dir.glob("*.md"))
    if not files:
        raise FileNotFoundError(f"No blog posts found in {blogs_dir}")

    posts_by_slug = {}
    raw_markdown = {}
    slug_dates = []

    for path in files:
        raw_text = path.read_text(encoding="utf-8")
        meta, body = parse_yaml_frontmatter(raw_text)
        validate_frontmatter(meta, path.name)

        slug = meta["slug"]
        pub_dt = datetime.fromisoformat(str(meta["published_at"]).replace("Z", "+00:00"))
        if pub_dt > as_of_dt and slug not in live_slugs:
            scheduled.append((slug, meta["published_at"]))
            continue
        if slug in posts_by_slug:
            raise ValueError(f"Duplicate slug '{slug}' in {path.name}")

        html_body, toc, word_count = compile_markdown_to_html(body)
        reading_time = meta.get("reading_time_minutes") or max(1, round(word_count / 200))

        post_data = {
            "slug": slug,
            "title": meta["title"],
            "description": meta["description"],
            "seo_title": meta.get("seo_title") or meta["title"],
            "seo_description": meta.get("seo_description") or meta["description"],
            "published_at": meta["published_at"],
            "updated_at": meta.get("updated_at") or meta["published_at"],
            "author": meta["author"],
            "category": meta["category"],
            "tags": meta["tags"],
            "reading_time_minutes": reading_time,
            "word_count": word_count,
            "featured": meta.get("featured", False),
            "og_image": meta.get("og_image") or f"{PUBLIC_BASE_URL}/assets/hero-product.jpg",
            "faqs": meta.get("faqs", []),
            "cross_links": meta.get("cross_links", []),
            "data_sources": meta.get("data_sources", []),
            "toc": toc,
            "html": html_body,
        }

        posts_by_slug[slug] = post_data
        raw_markdown[slug] = raw_text
        slug_dates.append((slug, meta["published_at"]))

    # Sort slugs descending by published_at
    slug_dates.sort(key=lambda x: x[1], reverse=True)
    ordered_slugs = tuple(s for s, _ in slug_dates)

    # Reverse indexes
    tags_index = {}
    categories_index = {}
    for slug in ordered_slugs:
        p = posts_by_slug[slug]
        for tag in p["tags"]:
            tags_index.setdefault(tag, []).append(slug)
        categories_index.setdefault(p["category"], []).append(slug)

    # Deterministic build datetime from newest post timestamp
    sorted_posts = [posts_by_slug[s] for s in ordered_slugs]
    latest_ts = max(p["updated_at"] for p in sorted_posts)
    latest_dt = datetime.fromisoformat(latest_ts.replace("Z", "+00:00"))

    # RSS feed
    feed_xml = generate_rss_feed(sorted_posts, latest_dt)

    # Machine readable index
    index_manifest = {
        "version": "1.0",
        "total_posts": len(ordered_slugs),
        "generated_at": latest_dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "posts": [
            {
                "slug": p["slug"],
                "title": p["title"],
                "description": p["description"],
                "published_at": p["published_at"],
                "updated_at": p["updated_at"],
                "url": f"{PUBLIC_BASE_URL}/blogs/{p['slug']}",
                "markdown_url": f"{PUBLIC_BASE_URL}/blogs/{p['slug']}.md",
                "author": p["author"],
                "category": p["category"],
                "tags": p["tags"],
                "word_count": p["word_count"],
                "reading_time_minutes": p["reading_time_minutes"],
            }
            for p in sorted_posts
        ]
    }
    index_json = json.dumps(index_manifest, indent=2)

    import pprint

    posts_repr = pprint.pformat(posts_by_slug, indent=2, sort_dicts=False)
    tags_repr = pprint.pformat(tags_index, indent=2, sort_dicts=False)
    categories_repr = pprint.pformat(categories_index, indent=2, sort_dicts=False)
    markdown_repr = pprint.pformat(raw_markdown, indent=2, sort_dicts=False)

    # Emit python module code
    return f'''"""Pre-compiled blog post registry for Employed by Guaq AI.

AUTO-GENERATED FILE. DO NOT EDIT BY HAND.
Edit markdown source in scraper/content/blogs/*.md and run:
    python scraper/scripts/maintenance/build_blogs.py
"""

BLOG_AS_OF = {as_of!r}

BLOG_SCHEDULED = {repr(tuple(sorted(scheduled)))}

BLOG_SLUGS = {repr(ordered_slugs)}

BLOG_POSTS = {posts_repr}

BLOG_TAGS = {tags_repr}

BLOG_CATEGORIES = {categories_repr}

BLOG_RAW_MARKDOWN = {markdown_repr}

BLOG_INDEX_JSON = """{index_json}"""

BLOG_FEED_XML = """{feed_xml}"""
'''


def _without_clock(code: str) -> str:
    return re.sub(r"^BLOG_AS_OF = .*$", "", code, flags=re.M)


def build(force: bool = False):
    """Main build process. Without --force, a rebuild that changes nothing but the clock
    leaves the file alone, so the daily publish workflow only commits when a post is due."""
    code_content = compile_all_blogs(BLOGS_DIR)
    if (not force and OUTPUT_FILE.exists()
            and _without_clock(OUTPUT_FILE.read_text(encoding="utf-8")) == _without_clock(code_content)):
        print("No post is due; blog_data.py unchanged")
        return
    OUTPUT_FILE.write_text(code_content, encoding="utf-8")
    print(f"Successfully compiled blog posts to {OUTPUT_FILE}")


if __name__ == "__main__":
    build(force="--force" in sys.argv)
