"""Company-wise job alerts: a Pro/Ultimate user tracks specific employers and sees a
notification (in-app now - email delivery is an explicitly deferred follow-up, see the
TODO on sync_notifications) when a new role at one of them is indexed.

WHY A LAZY READ-TIME SYNC, NOT A HOOK IN scraper.py's insert_many()
---------------------------------------------------------------------
insert_many() is the hottest path in the platform - every scrape run, every target,
thousands of times a day in production - and it deliberately does NOT use RETURNING
today (see its own comment: "execute_values doesn't easily return inserted vs updated
count directly with ON CONFLICT, so we just return the total"). Adding a RETURNING
clause to detect genuinely-new rows there would touch a hot path I cannot load-test from
here, for a feature only a small minority of Pro/Ultimate users with tracked companies
would ever trigger. Instead, sync_notifications() runs lazily - at read time, scoped to
one user's own tracked list, comparing against a per-user watermark - so scraper.py is
never touched and the cost is proportional to how many people are actually watching.

WHAT "ELIGIBLE" MEANS HERE (a real simplification, not silently overclaimed)
-------------------------------------------------------------------------
A notification is created for every new active row at a tracked company - not filtered
through the full resume/profile suitability score build_scored_jobs() computes for the
feed. Replicating that scoring here would mean re-running TF-IDF matching outside the
one place it already lives, for every tracked company on every sync. The practical
middle ground: is_active is checked (a pulled posting never notifies), and the feed
re-rank in dashboard.py's /api/jobs handler is what actually applies full eligibility -
a tracked company's roles surface at the top of the feed only if the user's own
eligibility filters already let them through. Notifications are broader (any new role,
not just eligible ones); the ranking is where "eligible" is enforced for real.
"""
from __future__ import annotations

import logging

try:
    import entities
except ImportError:
    from scraper import entities

try:
    import taxonomy
except ImportError:
    from scraper import taxonomy

log = logging.getLogger("job_scraper.company_alerts")

MAX_TRACKED = 25  # generous but bounded - unbounded tracking turns "roles from
                   # companies I picked" into "roles from everywhere", defeating the point

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS tracked_companies (
    id          SERIAL PRIMARY KEY,
    clerk_id    TEXT NOT NULL,
    company     TEXT NOT NULL,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE(clerk_id, company)
);
CREATE INDEX IF NOT EXISTS idx_tracked_companies_clerk ON tracked_companies (clerk_id);
CREATE INDEX IF NOT EXISTS idx_tracked_companies_company ON tracked_companies (company);
ALTER TABLE tracked_companies ADD COLUMN IF NOT EXISTS fields TEXT[] DEFAULT '{}';

CREATE TABLE IF NOT EXISTS company_alert_notifications (
    id          SERIAL PRIMARY KEY,
    clerk_id    TEXT NOT NULL,
    job_id      INTEGER NOT NULL,
    company     TEXT NOT NULL,
    role        TEXT NOT NULL,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    read_at     TIMESTAMPTZ,
    UNIQUE(clerk_id, job_id)
);
CREATE INDEX IF NOT EXISTS idx_company_alerts_clerk ON company_alert_notifications (clerk_id, read_at);

-- One row per user: the highest jobs.id already scanned for their tracked companies,
-- so sync_notifications() only ever looks forward from where it left off instead of
-- re-scanning the whole tracked-company history on every page load.
CREATE TABLE IF NOT EXISTS company_alert_sync_state (
    clerk_id            TEXT PRIMARY KEY,
    last_synced_job_id  INTEGER NOT NULL DEFAULT 0
);

-- Email digest bookkeeping (email_alerts.py). emailed_at marks a notification as sent, so
-- a digest never repeats an alert. ADD COLUMN IF NOT EXISTS keeps existing deployments
-- working: CREATE TABLE is a no-op on a table that already exists.
ALTER TABLE company_alert_notifications ADD COLUMN IF NOT EXISTS emailed_at TIMESTAMPTZ;
-- When role_alerts.py delivered this alert by email/Telegram (or found nothing to deliver
-- it on). NULL: still waiting for the next run, or for the account's next email batch (Pro monthly, Ultimate weekly).
ALTER TABLE company_alert_notifications ADD COLUMN IF NOT EXISTS delivered_at TIMESTAMPTZ;

CREATE TABLE IF NOT EXISTS email_alert_state (
    clerk_id      TEXT PRIMARY KEY,
    enabled       BOOLEAN NOT NULL DEFAULT FALSE,
    last_sent_at  TIMESTAMPTZ
);

-- Every verified inbound webhook, keyed by the provider's own event id. The primary key
-- makes a redelivered event (providers retry) a no-op instead of a double write.
CREATE TABLE IF NOT EXISTS webhook_events (
    provider     TEXT NOT NULL,
    event_id     TEXT NOT NULL,
    event_type   TEXT NOT NULL,
    received_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (provider, event_id)
);

-- Delivery status of each outbound email, keyed by Resend's email id, updated from the
-- Resend webhook (email.sent, email.delivered, email.bounced, ...).
CREATE TABLE IF NOT EXISTS email_deliveries (
    email_id    TEXT PRIMARY KEY,
    kind        TEXT NOT NULL DEFAULT 'alert',
    status      TEXT NOT NULL,
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
-- Who the email went to and what it was (notify_events.py), so the Resend webhook can credit
-- an open or a click to a person. Kept in step with notify_events.SCHEMA_SQL.
ALTER TABLE email_deliveries ADD COLUMN IF NOT EXISTS clerk_id TEXT;
ALTER TABLE email_deliveries ADD COLUMN IF NOT EXISTS topic TEXT;

-- Dodo subscription state the app needs between webhooks. past_due_ends_at is the deadline
-- of a grace window: Dodo sends it on subscription.past_due and does not return it from the API.
CREATE TABLE IF NOT EXISTS dodo_subscription_status (
    subscription_id   TEXT PRIMARY KEY,
    customer_id       TEXT,
    status            TEXT NOT NULL,
    past_due_ends_at  TIMESTAMPTZ,
    updated_at        TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Addresses Resend will no longer send to. Stored as a SHA-256 of the lowercased address,
-- never the address itself, so this table cannot be read back as a mailing list.
CREATE TABLE IF NOT EXISTS email_suppressions (
    address_hash  TEXT PRIMARY KEY,
    reason        TEXT NOT NULL,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    removed_at    TIMESTAMPTZ
);
"""


# Account notices: referrals received, support-ticket updates, suspensions and their appeal.
# Its own table, not company_alert_notifications, which is keyed to a job.
NOTICES_SQL = """
CREATE TABLE IF NOT EXISTS user_notices (
    id         SERIAL PRIMARY KEY,
    clerk_id   TEXT NOT NULL,
    kind       TEXT NOT NULL,
    title      TEXT NOT NULL,
    body       TEXT NOT NULL DEFAULT '',
    action     TEXT NOT NULL DEFAULT '',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    read_at    TIMESTAMPTZ
);
CREATE INDEX IF NOT EXISTS idx_user_notices_clerk ON user_notices (clerk_id, read_at);
"""


# The field chips on each tracked company (the profile card's ALERT_FIELDS), as the category
# subtrees they mean. Matched on category_path, not on the label text: "Data & AI" never
# appears in a path ("data_ai/..."), so a substring test silently matched nothing.
FIELD_CATEGORIES = {
    "software": ["engineering/software", "engineering/infra", "engineering/security"],
    "data & ai": ["data_ai"],
    "design": ["design"],
    "hardware": ["engineering/hardware", "engineering/core_eng"],
    "product": ["product"],
    "operations": ["operations"],
}


_ROOTS = {"business", "data_ai", "design", "education", "engineering", "finance", "healthcare",
          "hospitality", "legal", "media", "operations", "people", "product", "public", "trades"}


def matches_fields(fields: list, category_path: str, domain: str = "", title: str = "") -> bool:
    """Whether a role falls in any of the chosen fields. No fields chosen: every role does.
    A role with no category falls back to the field's name in its title or domain."""
    if not fields:
        return True
    cat = (category_path or "").lower()
    for f in fields:
        key = str(f).strip().lower()
        # A category path (what the card stores now: the company's own fields), or one of the
        # six labels it used to offer.
        prefixes = FIELD_CATEGORIES.get(key) or ([key] if "/" in key or key in _ROOTS else None)
        if prefixes and cat and any(cat == p or cat.startswith(p + "/") for p in prefixes):
            return True
        if not cat and key.split(" ")[0] in f"{domain or ''} {title or ''}".lower():
            return True
    return False


def company_variants(comp: str) -> list[str]:
    """Return all known variants of a company name (e.g. ['JPMorgan Chase', 'Jpmc', 'JPMorganChase'])."""
    comp = (comp or "").strip()
    if not comp:
        return []
    variants = {comp, comp.lower(), comp.title()}
    try:
        res = entities.resolve(comp)
        canon = res.get("canonical") or ""
        if canon:
            variants.add(canon)
            for alias, c_target in entities.ALIASES.items():
                if c_target == canon:
                    variants.add(alias)
                    variants.add(alias.title())
            disp = entities.CANONICAL_DISPLAY.get(canon)
            if disp:
                variants.add(disp)
    except Exception:
        pass
    return list(variants)


def search_companies(conn, q: str, limit: int = 15, index=None) -> list[str]:
    """Company names from the live index matching `q` - the autocomplete source, so a
    tracked company can only ever be a real, exact string already in jobs.company.
    Free text here would let "Stripe" and "stripe inc" both get tracked as different
    companies that never match anything.

    Names people actually type match too ("jpmc", "jp morgan", "tcs", "bofa"): `index` is
    the feed search's CompanyIndex (acronyms, squashed names, one employer under several
    names). Names starting with what was typed come first, then the rest, busiest first.

    Normalizes and dedupes suggestions to canonical company representations so search queries
    like 'TCS' and 'Tata Consultancy Services' or 'Jpmc' and 'JPMorganChase' return the
    single canonical suggestion card instead of separate redundant variants.
    """
    q = (q or "").strip()
    if not q:
        return []
    found = list(index.find(q, limit=50)) if index is not None else []
    with conn.cursor() as cur:
        cur.execute(
            "SELECT company FROM jobs WHERE is_active AND company ILIKE %s "
            "GROUP BY company ORDER BY (company ILIKE %s) DESC, COUNT(*) DESC LIMIT %s;",
            (f"%{q}%", f"{q}%", limit))
        return pick_companies(q, found, [r[0] for r in cur.fetchall()], limit)


def pick_companies(q: str, known: list, like: list, limit: int = 15) -> list[str]:
    """One suggestion per employer: what the name index knows `q` as, then the names containing it."""
    found = list(known) + [c for c in like if c not in known]
    deduped = []
    seen = set()
    for c in found:
        if not c:
            continue
        canon_disp = entities.canonical_display_name(c)
        canon_key = entities.rollup_key(c)
        if canon_key in seen:
            continue
        seen.add(canon_key)
        deduped.append(canon_disp)
        if len(deduped) >= limit:
            break
    return deduped


def list_tracked(conn, clerk_id: str) -> list[str]:
    with conn.cursor() as cur:
        cur.execute(
            "SELECT company FROM tracked_companies WHERE clerk_id = %s ORDER BY created_at;",
            (clerk_id,))
        return [r[0] for r in cur.fetchall()]


def list_tracked_details(conn, clerk_id: str) -> list[dict]:
    """Each tracked company, the fields chosen for it ([] = all), and the fields it actually
    has live roles in (the chips the card offers), busiest first."""
    with conn.cursor() as cur:
        cur.execute(
            "SELECT company, COALESCE(fields, '{}') FROM tracked_companies WHERE clerk_id = %s ORDER BY created_at;",
            (clerk_id,))
        rows = cur.fetchall()
        available = {}
        if rows:
            variant_map = {}
            all_variants = []
            for r in rows:
                c_variants = company_variants(r[0])
                variant_map[r[0]] = [v.lower() for v in c_variants]
                all_variants.extend(c_variants)
            cur.execute(
                "SELECT company, CASE WHEN position('/' in category_path) > 0"
                "  THEN split_part(category_path, '/', 1) || '/' || split_part(category_path, '/', 2)"
                "  ELSE category_path END AS field, COUNT(*) "
                "FROM jobs WHERE is_active AND (company = ANY(%s) OR LOWER(company) = ANY(%s)) AND COALESCE(category_path, '') <> '' "
                "GROUP BY 1, 2 ORDER BY 3 DESC;", (all_variants, [v.lower() for v in all_variants]))
            for comp, path, n in cur.fetchall():
                node = taxonomy.CATEGORY_INDEX.get(path)
                if node:
                    comp_low = comp.lower()
                    for parent_comp, v_lows in variant_map.items():
                        if comp_low in v_lows:
                            available.setdefault(parent_comp, []).append({"path": path, "label": node["name"], "count": n})
    return [{"company": r[0], "fields": list(r[1]) if r[1] else [], "available": available.get(r[0], [])[:12]}
            for r in rows]


def track(conn, clerk_id: str, company: str, fields: list[str] | None = None) -> list[str]:
    company = (company or "").strip()
    if not company:
        raise ValueError("company name required")
    with conn.cursor() as cur:
        cur.execute("SELECT COUNT(*) FROM tracked_companies WHERE clerk_id = %s;", (clerk_id,))
        if cur.fetchone()[0] >= MAX_TRACKED:
            raise ValueError(f"You can track up to {MAX_TRACKED} companies. Untrack one first.")
        if fields is not None:
            cur.execute(
                "INSERT INTO tracked_companies (clerk_id, company, fields) VALUES (%s, %s, %s) "
                "ON CONFLICT (clerk_id, company) DO UPDATE SET fields = EXCLUDED.fields;",
                (clerk_id, company, fields))
        else:
            cur.execute(
                "INSERT INTO tracked_companies (clerk_id, company) VALUES (%s, %s) "
                "ON CONFLICT (clerk_id, company) DO NOTHING;", (clerk_id, company))
        # Seed/advance the watermark to the current max job id so THIS company's
        # pre-existing postings never flood in as "new" notifications the next time
        # sync_notifications() runs - only postings from after this moment should. Never
        # moves the watermark backward (GREATEST): tracking a second company later must
        # not re-open notifications for a company already tracked, since sync scans
        # forward from one shared per-user watermark across every tracked company.
        # (Pre-existing roles at the newly-tracked company still surface immediately -
        # via the feed re-rank in dashboard.py, which reads the live tracked list fresh
        # on every request, not through this notification log at all.)
        cur.execute("SELECT COALESCE(MAX(id), 0) FROM jobs;")
        current_max = cur.fetchone()[0]
        cur.execute(
            "INSERT INTO company_alert_sync_state (clerk_id, last_synced_job_id) "
            "VALUES (%s, %s) ON CONFLICT (clerk_id) DO UPDATE SET "
            "last_synced_job_id = GREATEST(company_alert_sync_state.last_synced_job_id, %s);",
            (clerk_id, current_max, current_max))
    conn.commit()
    return list_tracked(conn, clerk_id)


def update_tracked_fields(conn, clerk_id: str, company: str, fields: list[str]) -> list[dict]:
    company = (company or "").strip()
    with conn.cursor() as cur:
        cur.execute(
            "UPDATE tracked_companies SET fields = %s WHERE clerk_id = %s AND company = %s;",
            (fields or [], clerk_id, company))
    conn.commit()
    return list_tracked_details(conn, clerk_id)


def untrack(conn, clerk_id: str, company: str) -> list[str]:
    with conn.cursor() as cur:
        cur.execute(
            "DELETE FROM tracked_companies WHERE clerk_id = %s AND company = %s;",
            (clerk_id, company))
    conn.commit()
    return list_tracked(conn, clerk_id)


def sync_notifications(conn, clerk_id: str) -> None:
    """Catches this user's notification log up to the live index, scoped to their own
    tracked companies only. Cheap and safe to call on every /api/user/notifications
    request: with no tracked companies it's one no-op SELECT; with some, it's a bounded
    scan forward from the watermark, never the whole jobs table.

    TODO(email): this is where an email send would hook in once a delivery provider is
    chosen - one call per newly-inserted notification row, right after the INSERT.
    Deferred per explicit instruction; in-app notifications ship without it.
    """
    details = list_tracked_details(conn, clerk_id)
    if not details:
        return
    tracked_names = [d["company"] for d in details]
    fields_map = {}
    expanded_tracked = []
    parent_map = {}
    for d in details:
        comp_name = d["company"]
        f = d.get("fields")
        v_list = company_variants(comp_name)
        expanded_tracked.extend(v_list)
        for v in v_list:
            parent_map[v.lower()] = comp_name
            if f:
                fields_map[v.lower()] = f
    expanded_low = [v.lower() for v in expanded_tracked]

    with conn.cursor() as cur:
        cur.execute(
            "SELECT last_synced_job_id FROM company_alert_sync_state WHERE clerk_id = %s;",
            (clerk_id,))
        row = cur.fetchone()
        last_id = row[0] if row else 0

        cur.execute(
            "SELECT id, company, title, industry_domain, category_path FROM jobs "
            "WHERE is_active AND (company = ANY(%s) OR LOWER(company) = ANY(%s)) AND id > %s ORDER BY id;",
            (expanded_tracked, expanded_low, last_id))
        new_rows = cur.fetchall()

        if new_rows:
            matching_rows = []
            for jid, comp, title, domain, cat in new_rows:
                if not matches_fields(fields_map.get(comp.lower()), cat, domain, title):
                    continue
                display_comp = parent_map.get(comp.lower(), comp)
                matching_rows.append((clerk_id, jid, display_comp, title))
            if matching_rows:
                cur.executemany(
                    "INSERT INTO company_alert_notifications (clerk_id, job_id, company, role) "
                    "VALUES (%s, %s, %s, %s) ON CONFLICT (clerk_id, job_id) DO NOTHING;",
                    matching_rows)
            new_watermark = max(jid for jid, _, _, _, _ in new_rows)
        else:
            # Still advance the watermark to the current max id even with nothing new,
            # so a user who tracks a company AFTER older roles already exist doesn't get
            # flooded with every pre-existing posting as a "new" notification the first
            # time sync runs for them.
            cur.execute("SELECT COALESCE(MAX(id), 0) FROM jobs;")
            new_watermark = cur.fetchone()[0]

        if new_watermark > last_id:
            cur.execute(
                "INSERT INTO company_alert_sync_state (clerk_id, last_synced_job_id) "
                "VALUES (%s, %s) ON CONFLICT (clerk_id) DO UPDATE SET last_synced_job_id = %s;",
                (clerk_id, new_watermark, new_watermark))
    conn.commit()


def list_notifications(conn, clerk_id: str, unread_only: bool = False, limit: int = 50,
                       include_alerts: bool = True) -> list[dict]:
    """Company alerts and account notices, newest first, as one list.

    Ids are prefixed so one mark-read call can address either table: "a:<id>" is a company
    alert, "n:<id>" is a notice. Company alerts keep their own fields; notices carry
    kind/title/body/action, and `action` is what the client turns into a button ("appeal").
    """
    with conn.cursor() as cur:
        read_filter = " AND read_at IS NULL" if unread_only else ""
        # In-app new-role alerts can be switched off (Profile, Notifications): then the tab
        # shows account notices only.
        alerts_filter = "" if include_alerts else " AND FALSE"
        cur.execute(
            "SELECT 'a:' || id, 'company_alert', '', '', '', company, role, created_at, read_at "
            "FROM company_alert_notifications WHERE clerk_id = %s" + read_filter + alerts_filter +
            " UNION ALL "
            "SELECT 'n:' || id, kind, title, body, action, '', '', created_at, read_at "
            "FROM user_notices WHERE clerk_id = %s" + read_filter +
            " ORDER BY created_at DESC LIMIT %s;",
            (clerk_id, clerk_id, limit))
        return [{"id": r[0], "kind": r[1],
                 "title": r[2] or (f"New role at {r[5]}" if r[1] == "company_alert" else "Notification"),
                 "body": r[3] or (f"{r[5]} posted an opening for {r[6]}." if r[1] == "company_alert" else ""),
                 "action": r[4],
                 "company": r[5], "role": r[6], "created_at": r[7], "read_at": r[8]}
                for r in cur.fetchall()]


def unread_count(conn, clerk_id: str, include_alerts: bool = True) -> int:
    with conn.cursor() as cur:
        cur.execute(
            "SELECT (SELECT COUNT(*) FROM company_alert_notifications WHERE clerk_id = %s AND read_at IS NULL"
            + ("" if include_alerts else " AND FALSE") + ")"
            " + (SELECT COUNT(*) FROM user_notices WHERE clerk_id = %s AND read_at IS NULL);",
            (clerk_id, clerk_id))
        return cur.fetchone()[0]


def add_notice(cur, clerk_id: str, kind: str, title: str, body: str = "", action: str = "") -> None:
    """Write one account notice inside the caller's transaction (pass its cursor)."""
    cur.execute(
        "INSERT INTO user_notices (clerk_id, kind, title, body, action) VALUES (%s, %s, %s, %s, %s);",
        (clerk_id, kind, title, body, action))


def mark_read(conn, clerk_id: str, notif_id=None) -> None:
    """notif_id=None marks every unread notification for this user read (the "mark all
    read" action). A key from list_notifications ("a:<id>" or "n:<id>") marks one row. A bare
    integer means a company alert, as before. Every write is scoped to clerk_id, so an id
    alone is never enough to mark someone else's notification."""
    with conn.cursor() as cur:
        if notif_id is None:
            cur.execute("UPDATE company_alert_notifications SET read_at = NOW() "
                        "WHERE clerk_id = %s AND read_at IS NULL;", (clerk_id,))
            cur.execute("UPDATE user_notices SET read_at = NOW() "
                        "WHERE clerk_id = %s AND read_at IS NULL;", (clerk_id,))
        else:
            key = str(notif_id)
            if key.startswith("n:"):
                table, raw = "user_notices", key[2:]
            else:
                table, raw = "company_alert_notifications", key[2:] if key.startswith("a:") else key
            cur.execute(f"UPDATE {table} SET read_at = NOW() WHERE clerk_id = %s AND id = %s;",
                        (clerk_id, int(raw)))
    conn.commit()
