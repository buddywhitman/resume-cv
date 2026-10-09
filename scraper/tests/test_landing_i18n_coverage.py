"""Full-page i18n coverage for the landing page's consumer-facing content (hero, "what
we do", "vs job boards", the filters teaser, the referral pitch, the final CTA, and the
footer) - previously only the header nav/buttons had data-i18n, so switching language
translated the header and left the entire body in English. Pins the coverage itself and
three real bugs found while building and verifying it:

1. t() used a truthy check (`d[key]`), so a deliberately EMPTY translation (some
   languages fold "The X for Y" into one phrase and leave the other slot blank) fell
   through to the English fallback - printing English mid-sentence for Japanese/Korean.
2. .skip-link used `left:-9999px` to hide it off-canvas. That's a physical offset, and
   in an RTL document (dir="rtl") "far to the left" is the genuine overflow direction,
   so the whole Arabic/Hebrew/Persian/Urdu landing page rendered with ~9999px of
   horizontal overflow - a real, pre-existing (not introduced this batch) breakage this
   work surfaced while testing Arabic.
3. The daily-count "N,NNN+ jobs" text is set once by a fetch callback outside the
   data-i18n system, so it stayed in whatever language was current the one time that
   fetch resolved - the literal "translates the header, not the generated content" bug
   this whole batch exists to fix, just hiding in a different call site.

The Enterprise/B2B pricing section, the org hiring-intel shell, and the suspended-
account screen are deliberately NOT covered - they're not consumer landing content a
job-seeking visitor reads, and translating a hiring-intelligence sales pitch into 16
consumer languages serves no one. The "vs job boards" comparison table's row-level
copy is also left in English as a scope cut (headings/copy above it ARE translated).
"""
import os
import re
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

TPL = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                        "dashboard_template.html"), encoding="utf-8").read()

LANDING_START = TPL.index('<div id="view-landing"')
LANDING_END = TPL.index('<div id="view-app"')
LANDING = TPL[LANDING_START:LANDING_END]

LANGS = ["en", "fr", "de", "es", "pt", "it", "nl", "ja", "zh", "ko", "ru", "ar",
         "id", "vi", "tr", "pl"]


def _lang_block(lang):
    marker = f'\n  {lang}: {{\n' if lang != "en" else None
    # en's block opener has an unusually long comment before it; anchor all blocks on
    # their own `_name:` line instead, which is unique and comment-free.
    name_idx = TPL.index(f'{lang}: {{')
    open_idx = TPL.index("_name:", name_idx)
    end_idx = TPL.index("\n  },", open_idx)
    return TPL[name_idx:end_idx]


class TestConsumerLandingSectionsAreFullyTagged(unittest.TestCase):
    """One key check per section: if the section's own tag/heading carries data-i18n,
    the section was covered by this batch (each was verified with a real Playwright
    render across all 16 languages during development)."""

    def test_hero(self):
        self.assertIn('data-i18n="hero_h1_prefix"', LANDING)
        self.assertIn('data-i18n="hero_sub1"', LANDING)
        self.assertIn('data-i18n="cta_primary"', LANDING)

    def test_what_we_do_section(self):
        self.assertIn('data-i18n="what_tag"', LANDING)
        self.assertIn('data-i18n="card1_title"', LANDING)
        self.assertIn('data-i18n="count1_label"', LANDING)

    def test_vs_job_boards_section(self):
        self.assertIn('data-i18n="boards_tag"', LANDING)
        self.assertIn('data-i18n="boards_h2_hl"', LANDING)

    def test_filters_teaser_section(self):
        self.assertIn('data-i18n="filters_tag"', LANDING)
        self.assertIn('data-i18n="chip_cgpa"', LANDING)

    def test_referral_section(self):
        self.assertIn('data-i18n="refer_tag"', LANDING)
        self.assertIn('data-i18n="refer_card1_title"', LANDING)
        self.assertIn('data-i18n="refer_cta"', LANDING)

    def test_final_cta_section(self):
        self.assertIn('data-i18n="cta2_h2_prefix"', LANDING)

    def test_footer(self):
        # f98b8b5 rebuilt the footer as a 3-column nav and deliberately dropped the
        # "Index updated continuously" line (footer_index_updated) - these are its keys now.
        self.assertIn('data-i18n="footer_tagline"', LANDING)
        for key in ("footer_col_platform", "footer_col_company", "footer_col_connect",
                    "footer_tos", "footer_privacy", "footer_refund"):
            self.assertIn(f'data-i18n="{key}"', LANDING)


class TestEveryUsedKeyResolvesInEveryLanguage(unittest.TestCase):
    def test_no_data_i18n_key_is_missing_from_any_language(self):
        used_keys = sorted(set(re.findall(r'data-i18n="([a-zA-Z0-9_]+)"', LANDING)))
        self.assertGreater(len(used_keys), 60, "expected the full landing-page key set")
        missing = {}
        for lang in LANGS:
            block = _lang_block(lang)
            block_keys = set(re.findall(r"(\w+):\s*[\"']", block))
            gap = [k for k in used_keys if k not in block_keys]
            if gap:
                missing[lang] = gap
        self.assertFalse(missing, f"keys missing per language: {missing}")


class TestEmptyStringIsAValidTranslation(unittest.TestCase):
    """Bug #1: t() must return a real (possibly empty) translation over the English
    fallback whenever the current language actually defines the key - even as ""."""

    def test_t_checks_key_presence_not_truthiness(self):
        i = TPL.index("function t(key, fallback)")
        body = TPL[i:i + 600]
        self.assertIn("key in d", body)
        self.assertNotIn("if (d && d[key])", body)

    def test_japanese_and_korean_hero_headline_has_no_leftover_english(self):
        """The regression this was caught by: ja/ko fold the whole headline into one
        phrase and leave hero_h1_suffix "" - a truthy check on "" fell through to the
        English fallback text captured in the DOM, printing "...Google for finding
        jobs" instead of stopping at "...Google"."""
        ja_block = _lang_block("ja")
        ko_block = _lang_block("ko")
        # The headline is no longer "The Google for finding jobs" (trademark, overclaim):
        # it is "Jobs you're actually eligible for", and ja/ko put the whole phrase in
        # the highlight + suffix, leaving the PREFIX legitimately "".
        self.assertIn('hero_h1_prefix: "",', ja_block)
        self.assertIn('hero_h1_prefix: "",', ko_block)
        self.assertIn('hero_h1_highlight: "あなたが本当に応募できる"', ja_block)
        self.assertIn('hero_h1_highlight: "실제로 지원 자격이 되는"', ko_block)


class TestSkipLinkSurvivesRTL(unittest.TestCase):
    """Bug #2: found while testing Arabic - an off-canvas hide via a large physical
    `left` offset extends scrollWidth in an RTL document instead of just hiding the
    element, because "far left" is the genuine overflow direction in RTL. Pre-existing
    (RTL support predates this batch), not introduced by it - found as a side effect of
    actually rendering the newly-translated Arabic page rather than just checking text."""

    def test_no_physical_large_offset_hides_the_skip_link(self):
        i = TPL.index(".skip-link{")
        rule = TPL[i:i + 400]
        self.assertNotIn("-9999px", rule)

    def test_visually_hidden_pattern_used_instead(self):
        i = TPL.index(".skip-link{")
        rule = TPL[i:TPL.index("}", i)]
        self.assertIn("clip:rect(0,0,0,0)", rule)
        self.assertIn("overflow:hidden", rule)

    def test_focus_state_still_makes_it_visible(self):
        i = TPL.index(".skip-link:focus{")
        rule = TPL[i:TPL.index("}", i)]
        self.assertIn("clip:auto", rule)
        self.assertIn("left:8px", rule)


class TestDailyCountRelabelsOnLanguageSwitch(unittest.TestCase):
    """Bug #3: the "N,NNN+ jobs" text is set by a fetch callback outside the
    data-i18n system, so switching language after the fetch resolved left it stuck in
    whichever language was current at fetch time."""

    def test_count_text_is_cached_and_reapplied_by_apply_lang(self):
        i = TPL.index("function applyLang()")
        body = TPL[i:TPL.index("\nfunction setLang", i)]
        self.assertIn("applyDailyCountText()", body)

    def test_reapply_helper_uses_the_translated_word_not_a_hardcoded_one(self):
        i = TPL.index("function applyDailyCountText()")
        body = TPL[i:TPL.index("\nfunction fetchLiveLandingStats", i)]
        self.assertIn('t("jobs", "jobs")', body)
        self.assertNotIn('+ " jobs"', body)


if __name__ == "__main__":
    unittest.main(verbosity=2)
