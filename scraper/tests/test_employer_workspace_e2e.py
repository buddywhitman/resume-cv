"""Chromium through Ops, employer and candidate pages with local PostgreSQL and fake providers."""

import hashlib
import json
import os
import re
import sys
import threading
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
from unittest.mock import patch
from uuid import uuid4

from playwright.sync_api import expect, sync_playwright
from psycopg2 import connect, sql
from psycopg2.pool import ThreadedConnectionPool

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

OPS_EMAIL = "ops@fixture.invalid"
OPS_PASSWORD = "local-browser-fixture"
IDENTITIES = {role: f"{role}@fixture.invalid" for role in ("recruiter", "analyst", "outsider")}
CLERK_HOST = "clerk.fixture.invalid"

CLERK_JS = """
(() => {
  const role = () => localStorage.getItem('fixture.user');
  window.Clerk = {
    async load() {}, addListener() {}, mountUserButton() {},
    get session() { return role() && {id: 'fixture_session', getToken: async () => role()}; },
    get isSignedIn() { return !!role(); },
    get user() { return role() && {id: 'user_' + role(), firstName: role(), organizationMemberships: []}; },
    openSignIn({forceRedirectUrl}) {
      const dialog = document.createElement('dialog');
      dialog.innerHTML = '<input type="email" aria-label="Fixture work email">' +
        '<button>Continue with email</button><button>Continue with SSO</button>';
      document.body.append(dialog);
      dialog.showModal();
      for (const button of dialog.querySelectorAll('button')) button.onclick = () => {
        localStorage.setItem('fixture.user', dialog.querySelector('input').value.split('@')[0]);
        location.assign(forceRedirectUrl);
      };
    },
    async signOut({redirectUrl}) { localStorage.removeItem('fixture.user'); location.assign(redirectUrl); }
  };
})();
"""


class TestEmployerBrowser(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not (os.environ.get("EMPLOYER_PILOT_TEST_DSN") or os.environ.get("DATABASE_URL")):
            raise unittest.SkipTest("Set EMPLOYER_PILOT_TEST_DSN to a local PostgreSQL test database")
        # Each page still gets a fresh isolated context. Avoid starting a browser per test.
        cls.browser = cls.enterClassContext(sync_playwright()).chromium.launch()
        cls.addClassCleanup(cls.browser.close)

    def setUp(self):
        dsn = os.environ.get("EMPLOYER_PILOT_TEST_DSN") or os.environ.get("DATABASE_URL")
        self.enterContext(patch.dict(os.environ, {
            "SKIP_DB_POOL": "true", "ENABLE_DEV_BYPASS": "false", "CLERK_SECRET_KEY": "",
            "ADMIN_EMAIL": OPS_EMAIL, "ADMIN_PASSWORD": OPS_PASSWORD,
            "EMPLOYER_GITHUB_TOKEN": "",
        }))
        import dashboard
        import employer_pilot

        self.app = dashboard
        self.enterContext(patch.object(dashboard, "ADMIN_EMAIL", OPS_EMAIL))
        # Hashed after the address is in place: the address is the salt.
        self.enterContext(patch.object(dashboard, "ADMIN_PASSWORD_HASH", dashboard.admin_password_hash(OPS_PASSWORD)))
        control = connect(dsn)
        self.addCleanup(control.close)
        control.autocommit = True
        schema = sql.Identifier("test_employer_browser_" + uuid4().hex)
        with control.cursor() as cur:
            cur.execute(sql.SQL("CREATE SCHEMA {}").format(schema))

        def drop_schema():
            with control.cursor() as cur:
                cur.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(schema))

        self.addCleanup(drop_schema)
        pool = ThreadedConnectionPool(1, 16, dsn, options=f"-c search_path={schema.string},public")
        self.addCleanup(pool.closeall)
        self.enterContext(patch.object(dashboard, "db_pool", dashboard._LeakProofPool(pool)))
        self.enterContext(patch.object(dashboard, "CLERK_FRONTEND_API", CLERK_HOST))
        self.enterContext(patch.object(dashboard, "verify_clerk_session_token",
                                      lambda token: {"sub": "user_" + token} if token in IDENTITIES else None))
        self.enterContext(patch.object(employer_pilot, "_provider_json", self.provider_json))
        dashboard.init_db_schema()
        self.job, self.posting, self.source = (str(uuid4()) for _ in range(3))
        self.careers = f"https://jobs.ashbyhq.com/fixture/{self.posting}"
        self.tracked = self.careers + "?utm_source=employed-pilot"
        self.records = {}
        self.requests = []
        self.positive = self.application(self.source, age=60)
        self.negative = self.application(None, age=60)
        with control.cursor() as cur:
            cur.execute(sql.SQL("SET search_path TO {},public").format(schema))
            cur.executemany("INSERT INTO users (clerk_id, verified_email) VALUES (%s,%s) "
                            "ON CONFLICT (clerk_id) DO UPDATE SET verified_email=EXCLUDED.verified_email",
                            [("user_" + role, email) for role, email in IDENTITIES.items()])
            cur.execute("""INSERT INTO jobs (fingerprint,target_id,company,title,url)
                         VALUES ('pilot-exact','fixture','Fixture Labs','Compiler Engineer',%s),
                                ('pilot-generic','fixture','Fixture Labs','Platform Engineer',%s),
                                ('pilot-closed','fixture','Fixture Labs','Closed Engineer',%s)
                         RETURNING id""", (self.careers, self.careers + "/other?department=systems", self.careers))
            self.indexed, self.generic, self.closed = [row[0] for row in cur.fetchall()]
            cur.execute("UPDATE jobs SET is_active=FALSE WHERE id=%s", (self.closed,))
        self.control = control
        server = dashboard._Server(("127.0.0.1", 0), dashboard.DashboardHandler)
        self.addCleanup(server.server_close)
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        self.addCleanup(worker.join, 5)
        self.addCleanup(server.shutdown)
        self.base = f"http://127.0.0.1:{server.server_port}"

    def application(self, source, proof="", eligible="yes", age=0, posting=None):
        app = str(uuid4())
        stamp = (datetime.now(timezone.utc) - timedelta(minutes=age)).isoformat()
        self.records[app] = {
            "id": app, "jobId": self.job, "createdAt": stamp, "updatedAt": stamp,
            "appliedViaJobPostingId": posting or self.posting, "status": "Active",
            "candidate": {"id": str(uuid4()), "name": "Never store this fixture name"},
            "source": {"id": source} if source else None,
            "applicationFormSubmissions": [{"submittedValues": {
                "work_location": eligible, "work_auth": "yes", "proof": proof,
            }}],
        }
        return app

    def provider_json(self, url, **options):
        host, path = urlsplit(url).netloc, urlsplit(url).path
        self.requests.append((host, path))
        if host == "api.ashbyhq.com":
            self.assertEqual(options["auth"], ("ashby-fixture", ""))
            data = options["json"]
            if path == "/application.list":
                self.assertEqual(data["jobId"], self.job)
                results = [{k: v for k, v in r.items() if k != "appliedViaJobPostingId"}
                           for r in self.records.values()]
            elif path == "/job.list":
                results = [{"id": self.job, "title": "Compiler Engineer", "status": "Open"}]
            elif path == "/job.info":
                results = {"id": self.job, "jobPostingIds": [self.posting]}
            elif path == "/jobPosting.info":
                yes_no = [{"value": "yes", "label": "Yes"}, {"value": "no", "label": "No"}]
                results = {"applicationFormDefinition": {"sections": [{"fields": [{"field": field} for field in (
                    {"path": "work_location", "type": "ValueSelect", "title": "Can you work from Bengaluru?", "selectableValues": yes_no},
                    {"path": "work_auth", "type": "ValueSelect", "title": "Work permit?", "selectableValues": yes_no},
                    {"path": "proof", "type": "LongText", "title": "Links to your work"})]}]}}
            elif path == "/candidate.info":
                results = {"id": data["id"], "profileUrl": "https://app.ashbyhq.com/candidates/" + data["id"]}
            else:
                self.assertEqual(path, "/application.info")
                results = dict(self.records[data["applicationId"]])
            return {"success": True, "results": results, "moreDataAvailable": False}
        self.fail(f"a sync must only read the ATS, not {host}{path}")

    def new_page(self, viewport=None):
        context = self.browser.new_context(viewport=viewport)
        self.addCleanup(context.close)

        def route_request(route):
            url = urlsplit(route.request.url)
            if url.netloc == urlsplit(self.base).netloc:
                route.continue_()
            elif url.netloc == CLERK_HOST:
                route.fulfill(content_type="application/javascript", body=CLERK_JS,
                              headers={"Access-Control-Allow-Origin": "*"})
            elif url.netloc == "jobs.ashbyhq.com":
                if route.request.method == "POST":
                    source = self.source if parse_qs(url.query).get("utm_source") == ["employed-pilot"] else None
                    proof = ("https://github.com/fixture/compiler https://github.com/fixture "
                             "https://github.com/upstream/compiler/pull/53")
                    app = self.application(source, proof if source else "")
                    route.fulfill(content_type="text/html", body=f"<h1>Application submitted</h1><output>{app}</output>")
                else:
                    route.fulfill(content_type="text/html", body=(
                        '<h1>Fixture careers page</h1><form method="post">'
                        '<button>Submit application</button></form>'
                    ))
            else:
                route.abort()

        context.route("**/*", route_request)
        page = context.new_page()
        page.set_default_timeout(15000)
        return page

    def sign_in(self, page, role, provider="email", path="/employers"):
        page.goto(self.base + path)
        page.locator("#signIn").click()
        page.get_by_label("Fixture work email").fill(IDENTITIES[role])
        page.get_by_role("button", name=f"Continue with {provider}").click()

    def write(self, button, path, status=200):
        with button.page.expect_response(lambda r: r.url.endswith(path) and r.request.method == "POST") as reply:
            button.click()
        res = reply.value
        self.assertEqual(res.status, status, res.text())
        return res.json()

    def create_org(self, ops, name, grants):
        ops.locator("#orgName").fill(name)
        for control in ops.locator("#orgWorkspaces input").all():
            control.set_checked(control.get_attribute("value") in grants)
        return self.write(ops.locator("#orgCreate"), "/api/admin/orgs")["organization"]["org_key"]

    def org_panel(self, ops, name, key):
        summary = ops.locator(".orgrow > summary").filter(has_text=name)
        body = ops.locator(f'.orgbody[data-org="{key}"]')
        if not body.is_visible():         # a row once opened stays open when the list redraws
            summary.click()
        expect(body).to_be_visible()
        return body

    def grant(self, ops, name, key, identity, role, grants):
        panel = self.org_panel(ops, name, key)
        panel.locator(".seatEmail").fill(IDENTITIES[identity])
        panel.locator(".seatRole").select_option(role)
        for control in panel.locator(".seatWorkspaceEdit input").all():
            control.set_checked(control.get_attribute("value") in grants)
        with ops.expect_response(lambda r: r.url.endswith("/api/admin/orgs") and r.request.method == "GET"):
            self.write(panel.locator(".seatAdd"), "/api/admin/orgs/seats")

    def employer_post(self, page, org, action, status, **fields):
        token = page.evaluate("Clerk.session.getToken()")
        res = page.request.post(self.base + "/api/employers", headers={"Authorization": "Bearer " + token},
                                data={"org_key": org, "action": action, **fields})
        self.assertEqual(res.status, status, res.text())
        return res.json()

    def row(self, page, app):
        return page.locator(f'#list tr[data-id="{app}"]')

    def open_row(self, page, app):
        page.locator(f'[data-open="{app}"]').click()
        expect(page.locator("#drawerChecks")).to_be_visible()

    def show(self, page, name, value):
        page.locator("#filters > summary").click()
        page.locator(f'[data-filter="{name}"]').select_option(value)
        page.locator("#filters > summary").click()

    def sync(self, page):
        page.locator("#sync").click()
        expect(page.locator("#status")).to_have_text("Ashby sync complete.", timeout=16000)
        expect(page.locator("#sync")).to_be_enabled()

    def test_employer_landing_brand_and_preview(self):
        page = self.new_page()
        page.goto(self.base + "/employers")
        brand = page.get_by_role("link", name="Employed by Guaq AI home")
        expect(brand.locator("img")).to_have_attribute("src", "/favicon.svg")
        expect(brand).to_have_css("color", "rgb(20, 17, 15)")
        expect(page.locator("body")).to_have_css("background-color", "rgb(255, 249, 236)")
        expect(page.locator("body")).to_have_css("font-family", '"Hanken Grotesk", system-ui, sans-serif')
        expect(page.locator("#hero-title")).to_have_css("font-family", '"Bricolage Grotesque", sans-serif')
        expect(page.get_by_role("heading", name="2 met, 1 to read")).to_be_visible()
        for width in (1366, 768, 390, 360):
            page.set_viewport_size({"width": width, "height": 844})
            self.assertTrue(page.evaluate("document.documentElement.scrollWidth === innerWidth"))
        radio = page.get_by_role("radio", name="Links they shared")
        radio.focus()
        radio.press("Space")
        expect(page.get_by_role("heading", name="Two links from the form")).to_be_visible()
        radio.press("ArrowDown")
        expect(page.get_by_role("heading", name="about two months")).to_be_visible()
        expect(page.locator("#signIn")).to_have_css("background-color", "rgb(204, 255, 51)")
        page.set_viewport_size({"width": 390, "height": 844})
        tops = page.evaluate("""[...document.querySelectorAll('.brand, #headerSignIn')].map(el => {
            const box = el.getBoundingClientRect(); return box.top + box.height / 2; })""")
        self.assertLess(abs(tops[0] - tops[1]), 4, "brand and sign-in share one row at 390 px")
        tall = page.locator(".site-header").bounding_box()["height"]
        self.assertLess(tall, 72, page.evaluate("""JSON.stringify([...document.querySelectorAll('.header-inner *')]
            .map(e => [e.tagName, e.className, e.id, Math.round(e.getBoundingClientRect().height), e.textContent.trim().slice(0, 30)]).filter(x => x[3] > 20))"""))
        page.locator("#headerSignIn").click()
        expect(page.get_by_label("Fixture work email")).to_be_visible()

    CONTRAST_JS = """root => {
      const rgb = c => { const m = c.match(/[\\d.]+/g).map(Number); return m.length < 4 ? [...m, 1] : m; };
      const lum = c => { const f = v => (v /= 255) <= .03928 ? v / 12.92 : ((v + .055) / 1.055) ** 2.4;
        return .2126 * f(c[0]) + .7152 * f(c[1]) + .0722 * f(c[2]); };
      const bad = [];
      for (const el of document.querySelectorAll(root + ' *')) {
        if (![...el.childNodes].some(n => n.nodeType === 3 && n.textContent.trim())) continue;
        if (!el.checkVisibility({visibilityProperty: true, opacityProperty: true})) continue;
        const layers = [];
        for (let up = el; up; up = up.parentElement) {
          const bg = rgb(getComputedStyle(up).backgroundColor);
          if (bg[3]) layers.push(bg);
          if (bg[3] === 1) break;
        }
        const ground = layers.reverse().reduce((under, top) => under
          ? [0, 1, 2].map(i => top[i] * top[3] + under[i] * (1 - top[3])) : top, null);
        const a = lum(rgb(getComputedStyle(el).color)), b = lum(ground);
        const ratio = (Math.max(a, b) + .05) / (Math.min(a, b) + .05);
        if (ratio < 4.5) bad.push(ratio.toFixed(2) + ' ' + el.textContent.trim().slice(0, 40));
      }
      return bad;
    }"""

    def assert_contrast(self, page, root="body"):
        for theme in ("light", "dark"):
            page.evaluate("t => document.documentElement.setAttribute('data-theme', t)", theme)
            page.wait_for_timeout(200)
            self.assertEqual(page.evaluate(self.CONTRAST_JS, root), [], theme)

    def test_public_page_says_only_what_works(self):
        page = self.new_page({"width": 390, "height": 844})
        page.goto(self.base + "/employers")
        self.assert_contrast(page)
        html = page.content()
        self.assertNotIn("noindex", html)
        self.assertNotIn("__PUBLIC_BASE_URL__", html)
        text = page.locator("#landing").inner_text().lower()
        for gone in ("model-assisted", "fast-track", "flagged", "fcra", "local law", "gdpr", "dpdp", "eu ai act",
                     "corroborated"):
            self.assertNotIn(gone, text)
        # Keep the calibration caveat on the public page.
        self.assertIn("no calibrated benchmarks", page.locator("#assessments").inner_text().lower())
        self.assertIn("/employers</loc>", self.app.SITEMAP_XML)

    def test_employer_workspace_and_confirmed_start(self):
        ops = self.new_page()
        ops.goto(self.base + "/admin")
        ops.get_by_label("Admin email").fill(OPS_EMAIL)
        ops.get_by_label("Password").fill(OPS_PASSWORD)
        ops.get_by_role("button", name="Sign in").click()
        ops.locator('a[href="#users"]').click()
        with ops.expect_response(lambda r: r.url.endswith("/api/admin/orgs")):
            ops.locator("#orgs > summary").click()
        expect(ops.locator("#orgWorkspaces input[value=employers]")).to_be_visible()
        org = self.create_org(ops, "Fixture Labs", {"employers", "quant", "gov", "vc"})
        self.grant(ops, "Fixture Labs", org, "recruiter", "org_admin", {"employers", "quant", "gov", "vc"})
        self.grant(ops, "Fixture Labs", org, "analyst", "analyst", {"employers"})
        # What is being typed survives a redraw, and a seat just added leaves the form empty.
        panel = self.org_panel(ops, "Fixture Labs", org)
        expect(panel.locator(".seatEmail")).to_have_value("")
        panel.locator(".seatEmail").fill("half-typed@example.com")
        panel.locator(".seatRole").select_option("org_admin")
        university = self.create_org(ops, "Fixture University", {"edu"})
        expect(ops.locator(".orgrow > summary").filter(has_text="Fixture University")).to_be_visible()
        expect(panel).to_be_visible()
        expect(panel.locator(".seatEmail")).to_have_value("half-typed@example.com")
        expect(panel.locator(".seatRole")).to_have_value("org_admin")
        panel.locator(".seatEmail").fill("")
        self.grant(ops, "Fixture University", university, "recruiter", "analyst", {"edu"})
        self.enterContext(patch.dict(os.environ, {"EMPLOYER_ASHBY_KEYS": json.dumps({org: "ashby-fixture"})}))

        recruiter = self.new_page()
        recruiter.goto(self.base + "/")
        expect(recruiter.get_by_role("link", name="For Employers").first).to_have_attribute("href", "/employers")
        self.sign_in(recruiter, "recruiter")
        recruiter.set_viewport_size({"width": 390, "height": 844})
        expect(recruiter.locator("#title")).to_have_text("Fixture Labs")
        expect(recruiter.locator("#landing")).to_be_hidden()
        expect(recruiter.locator("#workspaces a")).to_have_count(5)
        token = recruiter.evaluate("Clerk.session.getToken()")
        headers = {"Authorization": "Bearer " + token}
        for workspace in ("quant", "gov", "vc", "edu"):
            recruiter.locator("#workspaces > summary").click()
            recruiter.locator(f'#workspaces a[href*="workspace={workspace}"]').click()
            expect(recruiter.locator("#intelScreen")).to_be_visible(timeout=15000)
            scope_org = university if workspace == "edu" else org
            settings = recruiter.request.post(
                self.base + f"/api/intel/settings?org={scope_org}&workspace={workspace}",
                headers=headers, data={"settings": {"persona": workspace}},
            )
            self.assertEqual(settings.status, 200, settings.text())
            # On a phone the workspace picker lives in the drawer, not the header.
            recruiter.locator("#iaHdrBurger").click()
            picker = recruiter.get_by_role("combobox", name="Switch workspace")
            expect(picker).to_be_visible()
            self.assertEqual(parse_qs(urlsplit(recruiter.url).query),
                             {"view": ["intel"], "org": [scope_org], "workspace": [workspace]})
            self.assertEqual(parse_qs(urlsplit(picker.input_value()).query),
                             {"view": ["intel"], "org": [scope_org], "workspace": [workspace]})
            target = f"/employers?org={org}&workspace=employers"
            picker.select_option(target)
            expect(recruiter.locator("#title")).to_have_text("Fixture Labs")
        with self.subTest("cross-organization access"):
            settings = recruiter.request.post(
                self.base + f"/api/intel/settings?org={org}&workspace=edu",
                headers=headers, data={"settings": {"persona": "edu"}},
            )
            self.assertEqual(settings.status, 403, settings.text())
            self.employer_post(recruiter, university, "sync", 403, ashby_job_id=self.job)
            outsider = self.new_page()
            self.sign_in(outsider, "outsider", path=f"/employers?org={org}")
            expect(outsider.locator("#status")).to_contain_text("no Employers seat")
            self.employer_post(outsider, org, "sync", 403, ashby_job_id=self.job)

        # A role is set up from lists: no id and no JSON is typed.
        recruiter.get_by_role("button", name="Set up a role").click()
        recruiter.locator("#setupRole").select_option(label="Compiler Engineer")
        for question, name in (("Can you work from Bengaluru?", "Approved location"), ("Work permit?", "Work authorization")):
            block = recruiter.locator(".ask").filter(has_text=question)
            block.get_by_label(question, exact=True).check()
            block.get_by_label("Yes").check()
            block.get_by_label("Name in the applicant list").fill(name)
        recruiter.get_by_label("Question that asks for links to work").select_option(label="Links to your work")
        self.write(recruiter.get_by_role("button", name="Save and read applications"), "/api/employers")
        expect(recruiter.locator("#role")).to_have_value(self.job)
        expect(recruiter.locator("#status")).to_have_text("Ashby sync complete.", timeout=16000)

        panel = self.org_panel(ops, "Fixture Labs", org)
        panel.locator(".employerTarget").fill("fixture")
        panel.locator(".employerParameters").fill("utm_source=employed-all")
        self.write(panel.locator(".employerSaveTarget"), "/api/admin/orgs/apply-link")
        fields = {"Job": self.indexed, "Link": self.tracked, "Ashby": self.job,
                  "Source": self.source, "Positive": self.positive, "Negative": self.negative,
                  "Fee": 90000, "Currency": "USD", "Terms": "fixture-terms"}
        for suffix, value in fields.items():
            panel.locator(".employer" + suffix).fill(str(value))
        self.records[self.negative]["source"] = {"id": self.source}
        self.write(panel.locator(".employerSaveLink"), "/api/admin/orgs/apply-link", 400)
        self.records[self.negative]["source"] = None
        self.write(panel.locator(".employerSaveLink"), "/api/admin/orgs/apply-link")

        def partners():
            import employer_pilot
            with self.control.cursor() as cur:
                return employer_pilot.partner_jobs(cur, [{"id": i} for i in (self.indexed, self.generic, self.closed)])
        self.assertEqual(partners(), {self.indexed})
        candidate = self.new_page()
        generic = candidate.request.get(f"{self.base}/go/{self.generic}?s=email", max_redirects=0)
        self.assertEqual(generic.status, 302)
        self.assertEqual(parse_qs(urlsplit(generic.headers["location"]).query), {
            "department": ["systems"], "utm_source": ["employed-all"],
        })
        response = candidate.goto(f"{self.base}/go/{self.closed}?s=email")
        self.assertEqual(response.status, 410)
        # A bare request (curl, a link scanner) gets the link and is not an Apply click; a browser
        # opening the page is one.
        for headers in ({}, {"Sec-Fetch-Mode": "navigate"}):
            tracked = candidate.request.get(f"{self.base}/go/{self.indexed}?s=email", max_redirects=0, headers=headers)
            self.assertEqual(tracked.status, 302)
        self.assertEqual(tracked.headers["location"], self.tracked)
        candidate.goto(tracked.headers["location"])
        self.assertEqual(len(self.records), 2)
        with self.control.cursor() as cur:
            cur.execute("SELECT count(*) FROM apply_events WHERE job_id=%s", (self.indexed,))
            self.assertEqual(cur.fetchone()[0], 1)
        candidate.get_by_role("button", name="Submit application").click()
        attributed = candidate.locator("output").inner_text()
        candidate.goto(self.careers)
        candidate.get_by_role("button", name="Submit application").click()
        organic = candidate.locator("output").inner_text()
        rejected = self.application(None, "https://github.com/fixture/must-not-fetch", eligible="no")
        self.application(self.source, posting=str(uuid4()))
        self.application(None, eligible="")
        for _ in range(13):
            self.application(None)

        self.sync(recruiter)
        expect(recruiter.locator("#summary")).to_have_text("20 people in this list")
        expect(self.row(recruiter, rejected)).to_contain_text("1 met · 1 to check")
        expect(self.row(recruiter, attributed)).to_contain_text("3 links")
        expect(self.row(recruiter, attributed)).to_contain_text("Employed")
        self.open_row(recruiter, attributed)
        drawer = recruiter.locator("#drawer")
        expect(drawer).to_contain_text("Work authorization")
        expect(drawer).to_contain_text("Shared in the application, not checked")
        expect(drawer.get_by_role("link", name="https://github.com/upstream/compiler/pull/53")).to_be_visible()
        recruiter.keyboard.press("Escape")
        expect(drawer).to_be_hidden()
        # A requirement to check never hides what the applicant sent.
        self.open_row(recruiter, rejected)
        expect(drawer).to_contain_text("to check")
        expect(drawer.get_by_role("link", name="https://github.com/fixture/must-not-fetch")).to_be_visible()
        recruiter.locator("#drawerClose").click()
        self.assertEqual({host for host, _ in self.requests}, {"api.ashbyhq.com"})
        with self.control.cursor() as cur:
            cur.execute("SELECT findings::text FROM employer_applications WHERE application_id=%s", (attributed,))
            stored = cur.fetchone()[0]
            self.assertNotIn("Never store this fixture name", stored)
        self.show(recruiter, "source", "referral")
        expect(recruiter.locator("#list tbody tr")).to_have_count(1)
        self.assertTrue(recruiter.evaluate("document.documentElement.scrollWidth <= innerWidth"))

        actual = datetime.now(timezone.utc).date().isoformat()
        start = {"application_id": attributed, "actual_start": actual, "attested": True}
        self.employer_post(recruiter, org, "confirm-start", 400, **start)
        self.employer_post(recruiter, org, "confirm-start", 400, **{**start, "application_id": organic})
        self.write(panel.locator(".employerCommissions"), "/api/admin/orgs/commissions")
        expect(panel.locator(".employerLedger")).to_have_text("No confirmed starts.")
        self.records[attributed]["status"] = "Hired"
        self.write(panel.locator(".employerRemoveLink"), "/api/admin/orgs/apply-link")
        self.assertEqual(partners(), set())
        fallback = candidate.request.get(f"{self.base}/go/{self.indexed}?s=email", max_redirects=0)
        self.assertEqual(fallback.headers["location"], self.careers + "?utm_source=employed-all")
        self.write(panel.locator(".employerRemoveTarget"), "/api/admin/orgs/apply-link")
        fallback = candidate.request.get(f"{self.base}/go/{self.indexed}?s=email", max_redirects=0)
        self.assertEqual(fallback.headers["location"], self.careers)
        after_stop = self.application(self.source)
        self.sync(recruiter)
        with recruiter.expect_response(lambda r: "view=queue" in r.url and "source=" not in r.url and r.ok):
            recruiter.locator('[data-chip="source"]').click()
        expect(self.row(recruiter, after_stop)).to_be_visible()
        expect(self.row(recruiter, after_stop).locator(".tag")).to_have_count(0)
        # Hired people have left the ATS's active list.
        self.show(recruiter, "active", "all")
        self.show(recruiter, "source", "referral")
        expect(recruiter.locator("#list tbody tr")).to_have_count(1)

        analyst = self.new_page()
        self.sign_in(analyst, "analyst", "SSO")
        expect(analyst.locator("#title")).to_have_text("Fixture Labs")
        expect(analyst.locator("#workspaces a")).to_have_count(1)
        self.show(analyst, "active", "all")
        self.open_row(analyst, attributed)
        expect(analyst.locator("#drawerFoot form")).to_be_visible()
        expect(analyst.get_by_role("button", name="Confirm start")).to_have_count(0)
        self.assertNotIn("commission", json.dumps(analyst.evaluate("opened")))
        self.employer_post(analyst, org, "confirm-start", 403, **start)
        self.employer_post(recruiter, org, "confirm-start", 400, **{**start, "attested": False})
        tomorrow = (datetime.now(timezone.utc).date() + timedelta(days=1)).isoformat()
        self.employer_post(recruiter, org, "confirm-start", 400, **{**start, "actual_start": tomorrow})
        self.records[attributed]["source"] = None
        self.employer_post(recruiter, org, "confirm-start", 400, **start)
        self.records[attributed]["source"] = {"id": self.source}
        self.open_row(recruiter, attributed)
        drawer.get_by_label("Actual start date").fill(actual)
        drawer.get_by_label("I confirm this person started work on this date").check()
        self.write(drawer.get_by_role("button", name="Confirm start"), "/api/employers")
        expect(drawer).to_contain_text(f"Confirmed start {actual} · payable")
        self.employer_post(recruiter, org, "confirm-start", 200, **start)
        self.write(panel.locator(".employerCommissions"), "/api/admin/orgs/commissions")
        ledger = panel.locator(".employerLedger tbody tr")
        expect(ledger).to_have_count(1)
        expect(ledger).to_contain_text("90000")
        expect(ledger).to_contain_text("USD")
        panel.locator(".employerApplication").fill(attributed)
        self.write(panel.locator(".employerSettle"), "/api/admin/orgs/settle", 400)
        panel.locator(".employerState").select_option("disputed")
        self.write(panel.locator(".employerSettle"), "/api/admin/orgs/settle")
        expect(ledger).to_contain_text("disputed")
        panel.locator(".employerState").select_option("settled")
        panel.locator(".employerInvoice").fill("FIXTURE-INV-1")
        for _ in range(2):
            self.write(panel.locator(".employerSettle"), "/api/admin/orgs/settle")
        expect(ledger).to_have_count(1)
        expect(ledger).to_contain_text("FIXTURE-INV-1")
        panel.locator(".employerState").select_option("payable")
        self.write(panel.locator(".employerSettle"), "/api/admin/orgs/settle", 400)
        recruiter.reload()                # the open applicant is in the address, so it is open again
        expect(drawer).to_contain_text(f"Confirmed start {actual} · settled")

    # ------------------------------------------------------------------ the queue on its own
    def workspace(self, people=0, synced=True, role=True):
        """An organisation with an admin and an analyst seat, made directly instead of through Ops."""
        import employer_pilot as pilot
        org_key = "org_queue"
        with self.control.cursor() as cur:
            cur.execute("""INSERT INTO organizations (org_key,name,tier,seats_limit,workspaces)
                           VALUES (%s,'Queue Labs','team',5,%s) RETURNING id""", (org_key, ["employers"]))
            org = cur.fetchone()[0]
            for who, seat in (("recruiter", "org_admin"), ("analyst", "analyst")):
                cur.execute("""INSERT INTO organization_members (org_id,email,clerk_id,role,accepted_at,workspaces,invited_by)
                               VALUES (%s,%s,%s,%s,NOW(),%s,'ops')""",
                            (org, IDENTITIES[who], "user_" + who, seat, ["employers"]))
        self.enterContext(patch.dict(os.environ, {"EMPLOYER_ASHBY_KEYS": json.dumps({org_key: "ashby-fixture"})}))
        self.records.clear()
        made = [self.application(None, "https://a.example/work" if i % 2 else "", age=60 * 24 * (people - i))
                for i in range(people)]
        for i, app in enumerate(made):
            self.records[app]["candidate"]["name"] = f"Person {i:03d}"
            self.records[app]["currentInterviewStage"] = {"title": "Application Review"}
        if role:
            conn = self.app.db_pool.getconn()
            pilot.save_role(conn, org, {"ashby_job_id": self.job, "title": "Compiler Engineer",
                                        "rules": [{"id": "work_location", "label": "Approved location", "allowed": ["yes"]}],
                                        "evidence_field": "proof"})
            if synced:
                pilot.sync_role(conn, {"org_id": org, "org_key": org_key}, self.job)
            conn.commit()
            self.app.db_pool.putconn(conn)
        return org, made

    def signed_in(self, who="recruiter", path="/employers", viewport=None):
        page = self.new_page(viewport or {"width": 1440, "height": 900})
        page.add_init_script(f"localStorage.setItem('fixture.user', '{who}')")
        page.goto(self.base + path)
        return page

    VISIBLE = """[...document.querySelectorAll('#list tbody tr')].filter(row => {
        const box = row.getBoundingClientRect(); return box.top >= 0 && box.bottom <= innerHeight; }).length"""

    def test_queue_fits_the_screen_and_the_address_reproduces_it(self):
        _, made = self.workspace(people=40)
        page = self.signed_in()
        expect(page.locator("#list tbody tr")).to_have_count(25)
        expect(page.locator("#list tbody tr").first).to_contain_text("Person 000")
        expect(page.locator("#list tbody tr").first).to_contain_text("40 days")
        self.assertGreaterEqual(page.evaluate(self.VISIBLE), 12)
        self.assertLess(page.evaluate("document.querySelectorAll('button,input,select,textarea').length"), 100)
        self.assert_contrast(page, "#workspace")
        self.show(page, "evidence", "links")
        expect(page.locator("#list tbody tr")).to_have_count(20)
        page.locator("#filters > summary").click()
        page.locator('[data-filter="waiting"]').select_option("14")
        expect(page.locator("#list tbody tr")).to_have_count(13)
        address = page.url
        self.assertNotRegex(address, "Person|fixture.invalid|example")
        rows = "[...document.querySelectorAll('#list tbody tr')].map(row => row.dataset.id)"
        colleague = self.signed_in("analyst", address.removeprefix(self.base))
        expect(colleague.locator("#list tbody tr")).to_have_count(13)
        self.assertEqual(colleague.evaluate(rows), page.evaluate(rows))
        phone = self.signed_in(viewport={"width": 390, "height": 844})
        expect(phone.locator("#list tbody tr").first).to_contain_text("Person 000")
        self.assertGreaterEqual(phone.evaluate(self.VISIBLE), 7)
        self.assertTrue(phone.evaluate("document.documentElement.scrollWidth <= innerWidth"))

    def test_team_packet(self):
        org, made = self.workspace(people=500)
        page = self.signed_in()
        page.locator("#teamOpen").click()
        page.locator("#member").select_option(label="analyst@fixture.invalid · analyst")
        page.locator("#scope").select_option("assigned")
        page.locator("#assignments select").select_option("interviewer")
        page.locator("#accessSave").click()
        expect(page.locator("#accessStatus")).to_contain_text("Access saved")
        self.assert_contrast(page, "#team")
        page.locator("#teamClose").click()
        claims = [{"text": f"Built pipeline {i}", "lane": "private", "state": "self",
                   "facts": [], "note": "Removed an extra copy from the import."} for i in range(5)]
        with self.control.cursor() as cur:
            cur.execute("""INSERT INTO evidence_requests (id,org_id,ashby_job_id,application_id,token_hash,
                           expires_at,shared_at,status,snapshot) VALUES (%s,%s,%s,%s,'fixture',NOW()+interval '1 day',
                           NOW(),'shared',%s)""", (str(uuid4()), org, self.job, made[0], json.dumps({"claims": claims})))
        self.open_row(page, made[0])
        expect(page.locator(".packet .ev-claim")).to_have_count(5)
        self.assertTrue(page.evaluate("""[...document.querySelectorAll('.packet .ev-claim,.packet ol li,#drawerChecks li')]
                        .every(n => n.getBoundingClientRect().bottom <= drawerBody.getBoundingClientRect().bottom)"""))
        self.assert_contrast(page, "#drawer")
        for width in (320, 390, 768, 1440):
            page.set_viewport_size({"width": width, "height": 900})
            self.assertTrue(page.evaluate("""[drawer, drawerBody, drawerFoot].every(n => n.scrollWidth <= n.clientWidth)"""), width)
        person = self.signed_in("analyst", viewport={"width": 390, "height": 844})
        self.open_row(person, made[0])
        expect(person.locator(".packet ol li")).to_have_count(2)
        expect(person.locator("#drawerFoot form")).to_have_count(0)
        person.locator(".packet textarea").fill("Explained the rollback plan.")
        person.get_by_role("button", name="Save & see debrief").click()
        expect(person.locator(".packet q").last).to_have_text("Explained the rollback plan.")

    def test_queue_works_without_a_mouse(self):
        _, made = self.workspace(people=30)
        page = self.signed_in()
        focused = "document.activeElement.dataset.open || document.activeElement.id"
        page.wait_for_function("document.activeElement.dataset.open")
        self.assertEqual(page.evaluate(focused), made[0])
        page.keyboard.press("j")
        page.keyboard.press("j")
        page.keyboard.press("k")
        self.assertEqual(page.evaluate(focused), made[1])
        page.keyboard.press("Enter")
        expect(page.locator("#drawerName")).to_have_text("Person 001")
        self.assertIn("app=" + made[1], page.url)
        expect(page.locator("#drawerChecks q")).to_have_text("yes")
        self.assert_contrast(page, "#drawer")
        page.keyboard.press("j")                         # the next person, without closing
        expect(page.locator("#drawerName")).to_have_text("Person 002")
        page.keyboard.press("k")
        expect(page.locator("#drawerName")).to_have_text("Person 001")
        page.go_back()                                   # Back closes the drawer and keeps the row
        expect(page.locator("#drawer")).to_be_hidden()
        self.assertEqual(page.evaluate(focused), made[1])
        page.keyboard.press("n")                         # straight to a note
        expect(page.locator("#noteText")).to_be_focused()
        page.keyboard.type("Knows compilers, jokes about them")
        page.locator('#drawerFoot [data-kind="note"]').click()
        expect(page.locator("#drawerHistory")).to_contain_text("Knows compilers")
        page.keyboard.press("Escape")
        expect(page.locator("#drawer")).to_be_hidden()
        self.assertEqual(page.evaluate(focused), made[1])
        page.keyboard.press("m")                         # decided: gone from the list, on to the next
        expect(self.row(page, made[1])).to_have_count(0)
        page.wait_for_function("id => document.activeElement.dataset.open === id", arg=made[2])
        page.keyboard.press("u")
        expect(self.row(page, made[1])).to_have_count(1)
        page.wait_for_function("id => document.activeElement.dataset.open === id", arg=made[1])
        page.keyboard.press("h")
        expect(self.row(page, made[1])).to_have_count(0)
        with self.control.cursor() as cur:
            cur.execute("SELECT kind FROM employer_decisions ORDER BY id")
            self.assertEqual([kind for kind, in cur.fetchall()], ["note", "meet", "undo", "hold"])
            cur.execute("SELECT count(*) FROM employer_access_log WHERE application_id=%s", (made[1],))
            self.assertEqual(cur.fetchone()[0], 3)
        page.locator("#keysOn").uncheck()                # single-key shortcuts can be switched off
        page.locator("#list [data-open]").first.focus()
        page.keyboard.press("m")
        page.wait_for_timeout(300)
        self.assertEqual(page.locator("#total").inner_text(), "29 people, longest waiting first")

    def test_a_late_answer_does_not_wipe_the_note_being_typed(self):
        """Opened, closed and opened again for a note: the first request's answer must not redraw the drawer."""
        self.workspace(people=3)
        page = self.signed_in()
        page.wait_for_function("document.activeElement.dataset.open")
        held = []
        page.route("**/api/employers?*view=applicant*", lambda route: held.append(route) if not held else route.continue_())
        page.keyboard.press("Enter")
        expect(page.locator("#drawer")).to_be_visible()
        page.go_back()
        expect(page.locator("#drawer")).to_be_hidden()
        page.keyboard.press("n")
        expect(page.locator("#noteText")).to_be_focused()
        page.keyboard.type("Knows compilers")
        with page.expect_response("**/api/employers?*view=applicant*"):
            held[0].continue_()
        page.wait_for_timeout(200)
        expect(page.locator("#noteText")).to_be_focused()
        expect(page.locator("#noteText")).to_have_value("Knows compilers")

    def test_role_setup_previews_and_points_at_the_mistake(self):
        self.workspace(people=6)
        page = self.signed_in()
        page.locator("#setupOpen").click()
        page.locator("#setupRole").select_option(label="Compiler Engineer")
        block = page.locator(".ask").filter(has_text="Work permit?")
        block.get_by_label("Work permit?", exact=True).check()
        page.locator("#saveRole").click()
        expect(block.locator(".wrong")).to_have_text("Tick at least one accepted answer for “Work permit?”.")
        self.assertTrue(page.evaluate("document.activeElement.closest('.ask').dataset.question === 'work_auth'"))
        block.get_by_label("Yes").check()
        written = page.locator(".ask").filter(has_text="Links to your work")
        written.get_by_label("Links to your work", exact=True).check()
        expect(written).to_contain_text("A person reads this answer.")
        page.locator("#previewRole").click()
        expect(page.locator("#preview")).to_contain_text("The last 6 applications, nothing saved yet")
        expect(page.locator("#preview tbody tr").nth(1)).to_contain_text("Work permit?")
        self.assert_contrast(page, "#setup")
        page.set_viewport_size({"width": 390, "height": 844})
        self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= innerWidth"))
        page.go_back()
        expect(page.locator("#list tbody tr")).to_have_count(6)
        page.go_forward()
        page.locator("#setupRole").select_option(label="Compiler Engineer")
        page.locator("#closeRole").click()               # closing says what it does and asks once more
        expect(page.locator(".wrong")).to_contain_text("deletes them after 90 days")
        page.locator("#closeRole").click()
        expect(page.locator("#list")).to_contain_text("No role is set up yet.")

    def test_practice_by_keyboard(self):
        self.enterContext(patch.object(self.app, "PUBLIC_BASE_URL", self.base))
        _, made = self.workspace(people=3)
        page = self.signed_in("analyst")
        self.open_row(page, made[0])
        page.get_by_role("button", name="Ask only this person").click()
        page.get_by_label("Why only this person?").fill("Requested a practice link")
        page.get_by_role("button", name="Make the link").click()
        link = page.get_by_label("Send each person their own link").input_value().split("\t")[1]
        phone = self.new_page({"width": 390, "height": 844})
        errors = []
        phone.on("pageerror", lambda exc: errors.append(str(exc)))
        phone.goto(link)
        expect(phone.locator("#start")).to_be_visible()
        phone.locator("#start").press("Enter")
        phone.locator("#practiceBox > summary").press("Enter")
        phone.get_by_role("button", name="Start 25 minutes").press("Enter")
        expect(phone.locator("#practiceHeading")).to_have_text("Dispatch · Python")
        self.assert_contrast(phone, "#practiceBox")
        for width in (320, 390, 768, 1440, 390):
            phone.set_viewport_size({"width": width, "height": 844})
            self.assertTrue(phone.evaluate("document.documentElement.scrollWidth <= innerWidth"), width)
        options = phone.locator("#practice fieldset")
        with phone.expect_response(lambda res: "/api/evidence-request" in res.url and res.status == 200):
            options.first.locator("input").first.press("Space")
        phone.reload()
        expect(phone.locator("#start")).to_be_visible()
        # Time on the consent screen still counts toward the server deadline.
        phone.evaluate("() => { const now = Date.now(); Date.now = () => now + 120000; }")
        phone.locator("#start").press("Enter")
        expect(phone.get_by_role("timer")).to_have_text(re.compile(r"^(22|23):"))
        expect(options.first.locator("input").first).to_be_checked()
        for part, picks in [(1, [2]), (2, [0, 2, 4]), (4, [1, 3, 6])]:
            for pick in picks:
                options.nth(part).locator("input").nth(pick).press("Space")
        for select in options.nth(3).locator("select").all():
            select.press("End")
        phone.locator("#practice form button").press("Enter")
        expect(phone.locator("#practiceHeading")).to_have_text("Your private result")
        expect(phone.locator("#previewButton")).to_be_disabled()
        phone.locator("#includePractice").press("Space")
        phone.locator("#previewButton").press("Enter")
        expect(phone.locator("#preview")).to_contain_text("Agent review")
        preview = phone.locator("#preview").inner_text()
        phone.locator("#share").press("Enter")
        expect(phone.locator("#sharedView")).to_contain_text("Agent review")
        page.reload()
        expect(page.locator("#drawerBody")).to_contain_text("Agent review", timeout=15000)
        self.assertEqual(page.locator("#drawerBody .ev-claim").inner_text(), preview.strip())
        phone.locator("#withdraw").click()
        expect(phone.locator("#title")).to_contain_text("not sharing")
        page.reload()
        expect(page.locator("#drawerChecks")).to_be_visible()
        expect(page.locator("#drawerBody")).not_to_contain_text("Agent review")
        self.assertEqual(errors, [])

    def test_evidence_asked_previewed_shared_and_withdrawn(self):
        _, made = self.workspace(people=3)
        self.enterContext(patch.object(self.app, "PUBLIC_BASE_URL", self.base))
        page = self.signed_in("analyst")
        self.open_row(page, made[0])
        page.get_by_role("button", name="Ask only this person").click()
        page.get_by_role("button", name="Make the link").click()
        expect(page.locator("#drawerBody [role=alert]")).to_contain_text("Say why only this person is asked")
        page.get_by_label("Why only this person?").fill("They asked us how to show private work")
        page.get_by_role("button", name="Make the link").click()
        box = page.get_by_label("Send each person their own link")
        expect(box).to_have_value(re.compile("^Person 000\\thttp"))
        link = box.input_value().split("\t")[1]
        page.keyboard.press("Escape")
        expect(self.row(page, made[0])).to_contain_text("Asked")

        # The applicant, on a phone, without an account.
        phone = self.new_page({"width": 390, "height": 844})
        phone.goto(link)
        expect(phone.locator("#title")).to_have_text("Queue Labs would like to see your work")
        expect(phone.locator("#terms")).to_contain_text("They cannot see that you opened this page.")
        phone.locator("#start").click()
        heights = phone.evaluate("[...document.querySelectorAll('#lanes button')].map(b => { const r = b.getBoundingClientRect(); return [Math.round(r.width), Math.round(r.height)] + ''; })")
        self.assertEqual((len(heights), len(set(heights))), (4, 1), "four ways to answer, all the same size")
        phone.get_by_role("button", name="Private work").click()
        phone.get_by_label("What you did").fill("Cut ledger failures by half")
        phone.get_by_label("The problem, what you chose").fill("Two services wrote the same row.")
        phone.get_by_role("button", name="Writing").click()
        phone.get_by_label("What you did").nth(1).fill("Wrote up the outage")
        phone.get_by_label("Link").fill("https://ada.example/outage")
        phone.locator("#previewButton").click()
        expect(phone.locator("#preview .ev-claim")).to_have_count(2)
        expect(phone.locator("#preview")).to_contain_text("Private work, described")
        self.assert_contrast(phone, "main")
        self.assertTrue(phone.evaluate("document.documentElement.scrollWidth <= innerWidth"))
        preview = phone.locator("#preview").inner_html()
        page.reload()
        self.assertNotIn("ledger", json.dumps(page.evaluate("data")))
        phone.locator("#share").click()
        expect(phone.locator("#title")).to_have_text("Shared with Queue Labs")

        # The employer reads the same markup the applicant previewed.
        page.reload()
        expect(self.row(page, made[0])).to_contain_text("Evidence shared")
        self.open_row(page, made[0])
        expect(page.locator("#drawer .ev-claim")).to_have_count(2)
        self.assertEqual(page.locator("#drawer .ev").evaluate("el => el.parentElement.innerHTML"), preview)
        self.assertEqual(phone.locator("#sharedView").inner_html(), preview)
        page.keyboard.press("Escape")

        # Someone who was forwarded the link learns the employer and the role, nothing else.
        other = self.new_page()
        other.goto(link)
        expect(other.locator("#title")).to_have_text("This page is open in another browser")
        self.assertNotIn("ledger", other.content())

        phone.reload()
        phone.locator("#withdraw").click()
        expect(phone.locator("#title")).to_have_text("You are not sharing with Queue Labs")
        page.reload()
        expect(self.row(page, made[0])).to_contain_text("Chose not to share")
        self.open_row(page, made[0])
        expect(page.locator("#drawer .ev-claim")).to_have_count(0)

        # Everyone at a stage at once: one link each.
        self.assertEqual(self.employer_post(page, "org_queue", "ask-evidence", 200, role=self.job,
                                            stage="Application Review")["links"].__len__(), 2)

    def test_every_evidence_state_looks_the_same_and_a_dispute_comes_first(self):
        page = self.new_page()
        page.goto(self.base + "/evidence")
        expect(page.locator("#title")).to_have_text("This page opens from a link")
        fact = {"fact": "Merged into up/lib", "source_url": "https://github.com/up/lib/pull/4",
                "observed_at": "2026-12-25T00:00:00Z", "result": "yes", "dispute": ""}
        claims = [{"text": state, "lane": lane, "state": state, "link": "", "note": "", "facts": facts} for state, lane, facts in (
            ("backed", "code", [fact]), ("private", "private", []), ("private", "code", []),
            ("explain", "code", [{**fact, "dispute": "I paired on it"}]), ("unchecked", "code", [fact]))]
        page.evaluate("claims => { document.getElementById('previewBox').hidden = false; "
                      "renderEvidence(document.getElementById('preview'), {claims}); }", claims)
        looks = page.evaluate("""[...document.querySelectorAll('.ev-state')].map(el => { const s = getComputedStyle(el);
            return [s.color, s.backgroundColor, s.border, s.fontSize, s.fontWeight, s.padding, el.offsetHeight].join('|'); })""")
        self.assertEqual((len(looks), len(set(looks))), (5, 1))
        self.assertEqual(page.locator(".ev-state").all_inner_texts(),
                         ["Backed", "Private work, described", "Self-attested", "Needs an explanation",
                          "Could not be read on 25 Dec 2026"])
        disputed = page.locator(".ev-claim").nth(3).locator(".ev-facts li").inner_text()
        self.assertLess(disputed.index("I paired on it"), disputed.index("Merged into up/lib"))

    def test_private_evidence_onboarding(self):
        page = self.new_page({"width": 390, "height": 844})
        page.add_init_script("localStorage.setItem('fixture.user', 'analyst')")
        page.add_locator_handler(page.locator("#guaq-consent"),
                                 lambda: page.locator('#guaq-consent [data-c="denied"]').click())
        reads = []
        page.on("request", lambda req: reads.append(req.url) if "/api/evidence/" in req.url else None)
        page.goto(self.base + "/")
        page.wait_for_function("document.querySelector('#obWrap.on')")
        page.locator("#obNext").click()
        page.locator('[data-stage="professional"]:not([data-fresh])').first.click()
        page.locator('[data-pick="education"]').nth(2).click()
        for _ in range(12):
            if page.locator("#obEvidence").count():
                break
            page.locator("#obNext").click()
        expect(page.locator("#obEvidence")).to_be_visible()
        expect(page.locator("#obNext")).to_be_visible()
        with page.expect_request(lambda r: r.url.endswith("/api/user/onboarding") and
                                 r.method == "POST" and r.post_data_json.get("completed") is True):
            page.locator("#obEvidence").click()
        expect(page.locator("#evAdd")).to_be_visible(timeout=15000)
        self.assertFalse(reads, "Opening evidence should never contact GitHub")
        job = {"id": 8, "role": "Engineer", "co": "Fixture", "kind": "full_time",
               "employer_partner": True, "skills": [], "tags": [], "city": "London", "mins": 20}
        ordinary = dict(job, id=9, role="Designer")
        del ordinary["employer_partner"]
        page.route("**/api/jobs?*", lambda route: route.fulfill(json={"jobs": [job, ordinary], "total_count": 2}))
        page.goto(self.base + "/feed")
        expect(page.locator(".swipe-card").get_by_text("Hiring partner", exact=True)).to_be_visible()
        expect(page.locator(".swipe-card p").filter(has_text="may earn a referral fee")).to_be_visible()
        page.set_viewport_size({"width": 1440, "height": 960})
        page.reload()
        expect(page.locator('article.card[data-job="9"]')).to_be_visible()
        expect(page.locator('article.card[data-job="9"]')).not_to_contain_text("Hiring partner")
        page.locator('article.card[data-job="8"]').get_by_text("Hiring partner", exact=True).click()
        expect(page.locator("#detail")).to_contain_text("may earn a referral fee")

    def test_a_github_failure_keeps_the_last_good_evidence_with_its_date(self):
        import work_evidence
        good = {"version": work_evidence.VERSION, "id": 7, "login": "ada", "url": "https://github.com/ada", "missed": 0,
                "items": [{"kind": "pull", "name": "up/lib PR 4", "title": "", "url": "https://github.com/up/lib/pull/4",
                           "proof_url": "https://github.com/up/lib/pull/4/files", "backs": True, "facts": [], "skills": {}}]}
        page = self.new_page()
        post = lambda: page.request.post(self.base + "/api/evidence/refresh", data={"clerk_id": "user_analyst"},
                                         headers={"Authorization": "Bearer analyst"})
        with patch.object(self.app.clerk_oauth, "get_provider_token", return_value="t"):
            with patch.object(work_evidence, "collect", return_value=good):
                self.assertNotIn("could_not_read", post().json())
            with patch.object(work_evidence, "collect", side_effect=work_evidence.CouldNotRead("rate limited")):
                reply = post()
        self.assertEqual(reply.status, 200)
        self.assertTrue(reply.json()["could_not_read"])
        self.assertEqual(reply.json()["github"]["items"][0]["name"], "up/lib PR 4")
        self.assertEqual(reply.json()["github"]["checked_on"], datetime.now(timezone.utc).date().isoformat())

    def test_not_advancing_needs_the_drawer_and_a_reason(self):
        _, made = self.workspace(people=2)
        page = self.signed_in("analyst")
        self.assertNotIn("advance", page.locator("#actions").inner_text().lower())
        self.open_row(page, made[0])
        decline = page.locator('#drawerFoot [data-kind="decline"]')
        decline.click()
        expect(page.get_by_label("Reason, required")).to_be_focused()
        decline.click()
        expect(page.locator("#drawerFoot [role=alert]")).to_have_text("Choose a reason first.")
        page.get_by_label("Reason, required").select_option(index=1)
        decline.click()
        expect(page.locator("#drawer")).to_be_hidden()
        expect(page.locator("#list tbody tr")).to_have_count(1)
        page.locator('[data-chip="decision"]').click()
        expect(self.row(page, made[0])).to_contain_text("Do not advance")

    def test_queue_states(self):
        org, made = self.workspace(people=0, role=False)
        page = self.signed_in()
        expect(page.locator("#list")).to_contain_text("No role is set up yet.")
        colleague = self.signed_in("analyst")
        expect(colleague.locator("#list")).to_contain_text("Your admin is connecting the ATS.")
        import employer_pilot as pilot
        conn = self.app.db_pool.getconn()
        pilot.save_role(conn, org, {"ashby_job_id": self.job, "title": "Compiler Engineer", "rules": [], "evidence_field": "proof"})
        self.app.db_pool.putconn(conn)
        page.reload()
        expect(page.locator("#list")).to_contain_text("No applications read yet.")
        self.sync(page)
        expect(page.locator("#list")).to_contain_text("No applications for Compiler Engineer yet. Last read")
        for i in range(3):
            self.application(None, "https://a.example" if i else "")
        self.sync(page)
        expect(page.locator("#list tbody tr")).to_have_count(3)
        self.show(page, "waiting", "14")                 # nobody: say which filter to remove, and who it frees
        expect(page.locator("#list")).to_contain_text("Remove “Waiting 14 days or more” (3 people)")
        page.locator("#list button").click()
        expect(page.locator("#list tbody tr")).to_have_count(3)
        with self.control.cursor() as cur:
            cur.execute("UPDATE employer_roles SET sync_state='failed'")
        page.reload()
        expect(page.locator("#banner")).to_contain_text("The last sync failed. You are seeing what was read")
        expect(page.locator("#list tbody tr")).to_have_count(3)
        with self.control.cursor() as cur:
            cur.execute("UPDATE employer_roles SET sync_state='capped'")
        page.reload()
        expect(page.locator("#banner")).to_contain_text("Showing 500 applications of more.")
        # Loading: skeleton rows while the first answer is on its way.
        import employer_queue
        gate = threading.Event()
        real = employer_queue.queue
        with patch.object(employer_queue, "queue", lambda *a: gate.wait(10) and real(*a)):
            page.goto(page.url, wait_until="commit")
            expect(page.locator(".skeleton tr")).to_have_count(8)
            gate.set()
            expect(page.locator("#list tbody tr").first).to_contain_text("Never store")


if __name__ == "__main__":
    unittest.main()
