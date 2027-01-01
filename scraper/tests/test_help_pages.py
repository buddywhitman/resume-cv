"""Help guides and the in-product help layer (help_pages.py, help_content.py).

Pure functions and source assertions: no database, no server. The guides are public, so they
must carry no customer data, and the signed-in payload must hold one audience's help only.
"""
import json
import os
import pathlib
import re
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import help_content as C  # noqa: E402
import help_pages as H  # noqa: E402
import organizations as O  # noqa: E402

BASE = "https://jobs.example.test"
DASH = (ROOT / "dashboard.py").read_text(encoding="utf-8")
TPL = (ROOT / "dashboard_template.html").read_text(encoding="utf-8")


class Content(unittest.TestCase):
    def test_one_guide_per_audience(self):
        self.assertEqual(set(C.GUIDES), set(O.AUDIENCES))
        self.assertEqual(set(C.SLUGS), set(O.AUDIENCES))

    def test_every_guide_is_complete(self):
        for a, g in C.GUIDES.items():
            for key in ("name", "who", "questions", "start", "concepts", "tasks", "glossary", "faq", "trouble"):
                self.assertTrue(g.get(key), f"{a} guide has no {key}")
            self.assertGreaterEqual(len(g["tasks"]), 5, a)
            for t in g["tasks"]:
                for key in ("id", "title", "time", "steps", "result"):
                    self.assertTrue(t.get(key), f"{a}/{t.get('id')} has no {key}")
                self.assertGreaterEqual(len(t["steps"]), 3, f"{a}/{t['id']}")
            ids = [t["id"] for t in g["tasks"]]
            self.assertEqual(len(ids), len(set(ids)), f"{a} has a repeated task id")

    def test_every_tab_has_full_help(self):
        for t, (aud, label, purpose) in C.TABS.items():
            self.assertTrue(label and purpose, t)
            self.assertIn(aud, (None, *O.AUDIENCES), t)
            h = C.TAB_HELP.get(t)
            self.assertIsNotNone(h, f"tab {t} has no TAB_HELP")
            for key in ("measures", "source", "caveat", "first", "empty"):
                self.assertTrue(h.get(key), f"{t} has no {key}")
            self.assertEqual(len(h["first"]), 3, f"{t} coach card needs three steps")

    def test_every_tab_exists_in_the_workspace(self):
        for t in C.TABS:
            self.assertTrue(f'"{t}"' in TPL or f"'{t}'" in TPL, f"tab {t} not found in the template")

    def test_card_help_is_complete(self):
        self.assertGreater(len(C.CARD_HELP), 20)
        for title, h in C.CARD_HELP.items():
            self.assertEqual(title, title.lower(), "card keys are lowercase")
            for key in ("measures", "source", "caveat"):
                self.assertTrue(h.get(key), f"card {title!r} has no {key}")

    def test_sentences_are_short(self):
        long = []
        for g in C.GUIDES.values():
            for t in g["tasks"]:
                for s in t["steps"]:
                    if len(s.split()) > 45:
                        long.append(s[:60])
        self.assertEqual(long, [], "keep steps short")

    def test_no_customer_or_private_data(self):
        blob = json.dumps([C.GUIDES, C.TAB_HELP, C.CARD_HELP, C.CONCEPTS, C.SHARED_FAQ, C.SHARED_TROUBLE])
        emails = set(re.findall(r"[\w.+-]+@[\w-]+\.[\w.]+", blob))
        self.assertLessEqual(emails, {C.SUPPORT_EMAIL}, "only the support address may appear")
        self.assertNotRegex(blob, r"(?i)\b(acme|lorem ipsum|todo|tbd|xxx)\b")

    def test_recheck_entries_are_well_formed(self):
        self.assertTrue(C.RECHECK)
        for aud, where, why in C.RECHECK:
            self.assertTrue(aud == "all" or aud in C.GUIDES, aud)
            self.assertTrue(where and why)

    # Endpoints the guides skip on purpose: the workspace pages read them, no task needs a call.
    NOT_IN_GUIDES = {"facets", "roles", "overview", "technologies", "flow", "news", "geography", "lm_meta", "lm_skill_tree", "entity"}

    def test_every_intel_endpoint_is_in_a_guide_or_listed_as_skipped(self):
        import dashboard
        blob = " ".join(str(g.get("api")) + " " + str(g.get("tasks")) for g in C.GUIDES.values()) + " " + " ".join(
            " ".join(map(str, v)) if isinstance(v, (list, tuple)) else str(v) for v in C.API_BASICS)
        missing = [k for k in dashboard.INTEL_API_DOCS if k not in blob and k not in self.NOT_IN_GUIDES]
        self.assertEqual(missing, [], "add these endpoints to a guide's api list, or to NOT_IN_GUIDES")

class Pages(unittest.TestCase):
    def test_index_basics_and_guides_render(self):
        pages = [H.index_page(BASE), H.basics_page(BASE)] + [H.guide_page(s, BASE) for s in C.AUDIENCE_OF_SLUG]
        for title, desc, body, ld in pages:
            self.assertTrue(title and desc and "<h1>" in body)
            json.dumps(ld)
            self.assertNotIn("{{", body)
            self.assertNotIn("None", re.sub(r"<[^>]+>", "", body))

    def test_guide_has_howto_and_faq_structured_data(self):
        _t, _d, body, ld = H.guide_page("universities", BASE)
        kinds = [x["@type"] for x in ld]
        self.assertIn("FAQPage", kinds)
        self.assertEqual(kinds.count("HowTo"), len(C.GUIDES["university"]["tasks"]))
        self.assertIn("BreadcrumbList", kinds)

    def test_guide_links_resolve_inside_the_page(self):
        _t, _d, body, _ld = H.guide_page("government", BASE)
        ids = set(re.findall(r'id="([^"]+)"', body))
        for target in re.findall(r'href="#([^"]+)"', body):
            self.assertIn(target, ids, f"dead in-page link #{target}")

    def test_a_guide_never_shows_another_audiences_tabs(self):
        _t, _d, body, _ld = H.guide_page("universities", BASE)
        text = re.sub(r"<[^>]+>", " ", body)
        own = " ".join(l for (a, l, _p) in C.TABS.values() if a in (None, "university"))
        for t, (aud, label, _p) in C.TABS.items():
            # Skip labels that are a word of an allowed label ("Compare" in "Compare concepts").
            if aud not in (None, "university") and label not in own:
                self.assertNotIn(f"<td>{label}</td>", body)
                if label == "Evidence":          # an ordinary word in this guide's own prose
                    continue
                self.assertNotIn(label, text, f"{label} ({aud}) leaked into the universities guide")

    def test_llms_and_sitemap_cover_every_page(self):
        lines = H.llms_lines(BASE)
        for p in H.sitemap_paths():
            self.assertIn(BASE + p, lines)
        self.assertEqual(len(H.sitemap_paths()), 2 + len(C.SLUGS))


class SignedInPayload(unittest.TestCase):
    def test_payload_holds_one_audience_only(self):
        for a in O.AUDIENCES:
            p = H.payload(a)
            self.assertEqual(p["audience"], a)
            for t in p["tabs"]:
                self.assertIn(C.TABS[t][0], (None, a), f"{t} is not for {a}")
            self.assertTrue(p["guide_url"].endswith(C.SLUGS[a]))
            names = {C.GUIDES[x]["name"] for x in C.GUIDES if x != a}
            blob = json.dumps(p["tasks"])
            for n in names:
                self.assertNotIn(n, blob)

    def test_unknown_audience_is_refused(self):
        with self.assertRaises(KeyError):
            H.payload("everyone")

    def test_center_js_is_valid_looking_and_uses_the_server_audience(self):
        js = H.CENTER_JS
        self.assertIn("/api/help", js)
        self.assertIn("guaq.help.seen.", js)
        self.assertEqual(js.count("("), js.count(")"))
        self.assertEqual(js.count("{"), js.count("}"))


class Wiring(unittest.TestCase):
    def test_server_serves_help(self):
        for needle in ("help_pages.llms_lines", "help_pages.sitemap_paths", '"/help/center.js"',
                       'path == "/api/help"', "render_help_page"):
            self.assertIn(needle, DASH)

    def test_api_help_cannot_be_pointed_at_another_audience_by_a_seat(self):
        block = DASH.split('elif path == "/api/help":', 1)[1].split('elif path.startswith("/api/intel/")', 1)[0]
        # Only staff (seat_ent is None) may choose with ?persona=; a seat uses its own audience.
        self.assertIn("if seat_ent is None:", block)
        self.assertIn('seat_ent.get("audience")', block)

    def test_template_loads_the_help_layer_once(self):
        self.assertIn("/help/center.js", TPL)
        self.assertIn("_iaHelpLoaded", TPL)


class RenderedPages(unittest.TestCase):
    def test_dashboard_renders_each_help_page(self):
        import dashboard
        for which in ("", "basics", *C.AUDIENCE_OF_SLUG):
            html = dashboard.render_help_page(which)
            self.assertIn("<h1>", html)
            self.assertIn("/help", html)

    def test_llms_txt_and_sitemap_list_help(self):
        import dashboard
        self.assertIn("/help/universities", dashboard.llms_txt_text() if hasattr(dashboard, "llms_txt_text") else dashboard.llms_full_markdown())
        self.assertIn("/help/basics", dashboard.llms_full_markdown())


if __name__ == "__main__":
    unittest.main()


class LlmsListsMap(unittest.TestCase):
    def test_map_and_jobs_hubs_are_in_llms_txt(self):
        import dashboard
        t = dashboard.llms_txt()
        self.assertIn("/map)", t)
        self.assertIn("/jobs)", t)


class ShareButton(unittest.TestCase):
    def test_cards_and_detail_share_the_go_link(self):
        t = open(os.path.join(os.path.dirname(__file__), "..", "dashboard_template.html"), encoding="utf-8").read()
        self.assertIn("data-share-job", t)
        self.assertIn('"/go/" + id', t)
        self.assertIn("navigator.share", t)
        self.assertIn("navigator.clipboard.writeText", t)
        # Report sits left of Share on the card; Share leads the detail header
        self.assertIn("</button>' + shareBtn(j) +", t)
        self.assertIn('<div class="detail-close">\' + shareBtn(j)', t)


class MapFunnelEvents(unittest.TestCase):
    """The map reports the steps of the reel funnel; the campaign and creator ride along as
    PostHog super properties (landing_utm_*), never the referral code."""

    def test_map_emits_each_funnel_step(self):
        here = os.path.dirname(__file__)
        js = open(os.path.join(here, "..", "jobmap.js"), encoding="utf-8").read()
        for name in ("map_view", "map_pin_open", "map_filter", "map_apply_click", "map_upgrade_click", "map_signin_click"):
            self.assertIn(name, js)

    def test_creator_utm_is_kept_and_the_host_passes_track(self):
        here = os.path.dirname(__file__)
        html = open(os.path.join(here, "..", "dashboard_template.html"), encoding="utf-8").read()
        self.assertIn('"utm_campaign","utm_content"', html)
        self.assertIn("track: function(n, p){ track(n, p); }", html)


class SignedInFunnelStep(unittest.TestCase):
    def test_sign_in_is_reported_once_per_session_and_pro_comes_from_the_webhook(self):
        here = os.path.dirname(__file__)
        html = open(os.path.join(here, "..", "dashboard_template.html"), encoding="utf-8").read()
        self.assertIn('track("signed_in"', html)
        self.assertIn("guaq.signedInSent", html)
        py = open(os.path.join(here, "..", "dashboard.py"), encoding="utf-8").read()
        self.assertIn('analytics.capture("plan_changed"', py)


class MapCtaLayout(unittest.TestCase):
    def test_the_two_map_links_are_separate_buttons_not_one_run_on_line(self):
        here = os.path.dirname(__file__)
        src = open(os.path.join(here, "..", "map_hubs.py"), encoding="utf-8").read()
        self.assertIn('class="mh-cta"', src)
        self.assertIn('class="mh-btn alt"', src)
        self.assertNotIn('<p class="hub-cta"><a href="{_e(_feed_link(spec))}">', src)


class MapDockClearsAttribution(unittest.TestCase):
    def test_the_sign_in_button_sits_above_the_map_credit(self):
        here = os.path.dirname(__file__)
        js = open(os.path.join(here, "..", "jobmap.js"), encoding="utf-8").read()
        self.assertIn(".jm-dock{position:absolute;left:50%;bottom:40px;", js)
