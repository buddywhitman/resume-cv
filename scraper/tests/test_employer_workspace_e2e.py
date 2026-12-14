"""Chromium through Ops, employer and candidate pages with local PostgreSQL and fake providers."""

import base64
import hashlib
import json
import os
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
    def setUp(self):
        dsn = os.environ.get("EMPLOYER_PILOT_TEST_DSN") or os.environ.get("DATABASE_URL")
        if not dsn:
            self.skipTest("Set EMPLOYER_PILOT_TEST_DSN to a local PostgreSQL test database")
        self.enterContext(patch.dict(os.environ, {
            "SKIP_DB_POOL": "true", "ENABLE_DEV_BYPASS": "false", "CLERK_SECRET_KEY": "",
            "ADMIN_EMAIL": OPS_EMAIL, "ADMIN_PASSWORD": OPS_PASSWORD,
            "EMPLOYER_MODEL_URL": "https://model.fixture.invalid/chat/completions",
            "EMPLOYER_MODEL_NAME": "small-fixture", "EMPLOYER_MODEL_TOKEN": "", "EMPLOYER_GITHUB_TOKEN": "",
        }))
        import dashboard
        import employer_pilot

        self.app = dashboard
        self.enterContext(patch.multiple(
            dashboard,
            ADMIN_EMAIL=OPS_EMAIL,
            ADMIN_PASSWORD_HASH=hashlib.sha256(OPS_PASSWORD.encode()).hexdigest(),
        ))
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
        self.model_inputs = []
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
        self.browser = self.enterContext(sync_playwright()).chromium.launch()
        self.addCleanup(self.browser.close)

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
            else:
                self.assertEqual(path, "/application.info")
                results = dict(self.records[data["applicationId"]])
            return {"success": True, "results": results, "moreDataAvailable": False}
        if host == "model.fixture.invalid":
            payload = json.loads(options["json"]["messages"][1]["content"])
            self.model_inputs.append(payload)
            findings = {"findings": [{"criterion": 0, "evidence": 0, "support": "supported",
                                      "quote": "a Rust compiler pass"}]}
            return {"choices": [{"message": {"content": json.dumps(findings)}}]}
        self.assertEqual(host, "api.github.com")
        responses = {
            "/users/fixture": {"created_at": "2019-01-02T00:00:00Z", "public_repos": 2},
            "/users/fixture/repos": [{"fork": False, "pushed_at": datetime.now(timezone.utc).isoformat()},
                                     {"fork": True, "pushed_at": "2020-01-01T00:00:00Z"}],
            "/repos/upstream/compiler/pulls/53": {
                "merged_at": "2025-06-07T00:00:00Z", "user": {"login": "fixture"}, "title": "Add a compiler pass",
            },
            "/repos/upstream/compiler/pulls/53/files": [{"patch": "+impl OptimizationPass for FixturePass {}"}],
            "/repos/fixture/compiler": {"description": "Rust compiler work", "fork": False},
            "/repos/fixture/compiler/languages": {"Rust": 2700},
            "/repos/fixture/compiler/readme": {
                "encoding": "base64", "content": base64.b64encode(b"Implemented a Rust compiler pass.").decode(),
            },
        }
        return responses[path]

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
        page.set_default_timeout(8000)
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
        if not body.is_visible():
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
        expect(page.get_by_role("heading", name="Location requirement met")).to_be_visible()
        for width in (1366, 768, 360):
            page.set_viewport_size({"width": width, "height": 844})
            self.assertTrue(page.evaluate("document.documentElement.scrollWidth === innerWidth"))
        radio = page.get_by_role("radio", name="Public work evidence")
        radio.focus()
        radio.press("Space")
        expect(page.get_by_role("heading", name="Merged pull request found")).to_be_visible()
        radio.press("ArrowDown")
        expect(page.get_by_role("heading", name="Ask about production ownership")).to_be_visible()
        expect(page.locator("#signIn")).to_have_css("background-color", "rgb(204, 255, 51)")
        page.locator("#headerSignIn").click()
        expect(page.get_by_label("Fixture work email")).to_be_visible()

    def test_employer_workspace_and_confirmed_start(self):
        ops = self.new_page()
        ops.goto(self.base + "/admin")
        ops.get_by_label("Admin email").fill(OPS_EMAIL)
        ops.get_by_label("Password").fill(OPS_PASSWORD)
        ops.get_by_role("button", name="Sign in").click()
        ops.get_by_role("link", name="Users & accounts").click()
        with ops.expect_response(lambda r: r.url.endswith("/api/admin/orgs")):
            ops.locator("#orgs > summary").click()
        expect(ops.locator("#orgWorkspaces input[value=employers]")).to_be_visible()
        org = self.create_org(ops, "Fixture Labs", {"employers", "quant", "gov", "vc"})
        self.grant(ops, "Fixture Labs", org, "recruiter", "org_admin", {"employers", "quant", "gov", "vc"})
        self.grant(ops, "Fixture Labs", org, "analyst", "analyst", {"employers"})
        university = self.create_org(ops, "Fixture University", {"edu"})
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
            recruiter.locator(f'#workspaces a[href*="workspace={workspace}"]').click()
            expect(recruiter.locator("#intelScreen")).to_be_visible()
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

        recruiter.get_by_text("Configure an ATS role").click()
        form = recruiter.locator("#roleForm")
        form.get_by_label("Role title").fill("Compiler Engineer")
        form.get_by_label("ATS requisition ID").fill(self.job)
        form.get_by_label("Eligibility rules (JSON)").fill(json.dumps([
            {"id": "work_location", "label": "Approved location", "allowed": ["yes"]},
            {"id": "work_auth", "label": "Work authorization", "allowed": ["yes"]},
        ]))
        form.get_by_label("Evidence URL field ID").fill("proof")
        form.get_by_label("Evidence criteria, one per line").fill("Rust compiler development")
        form.get_by_label("Enable model verification").check()
        self.write(form.get_by_role("button", name="Save role"), "/api/employers")
        expect(recruiter.locator("#role")).to_have_value(self.job)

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

        candidate = self.new_page()
        generic = candidate.request.get(f"{self.base}/go/{self.generic}?s=email", max_redirects=0)
        self.assertEqual(generic.status, 302)
        self.assertEqual(parse_qs(urlsplit(generic.headers["location"]).query), {
            "department": ["systems"], "utm_source": ["employed-all"],
        })
        response = candidate.goto(f"{self.base}/go/{self.closed}?s=email")
        self.assertEqual(response.status, 410)
        tracked = candidate.request.get(f"{self.base}/go/{self.indexed}?s=email", max_redirects=0)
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
        expect(recruiter.locator("#summary")).to_have_text("20 applications in view · 1 verified Employed referrals")
        card = recruiter.locator("article").filter(has_text=attributed)
        expect(card).to_contain_text("Work authorization · meets")
        expect(card).to_contain_text("Rust 2,700 bytes")
        expect(card).to_contain_text("public GitHub account")
        expect(card).to_contain_text("Add a compiler pass")
        expect(card.get_by_role("link", name="public pull request")).to_have_attribute(
            "href", "https://github.com/upstream/compiler/pull/53")
        expect(card).to_contain_text("Model-assisted claim review")
        expect(card.get_by_role("link", name="Rust compiler development · supported")).to_have_attribute(
            "href", "https://github.com/fixture/compiler")
        expect(card.locator("q")).to_have_text("a Rust compiler pass")
        expect(recruiter.locator("article").filter(has_text=rejected)).to_contain_text("Approved location · review")
        self.assertEqual(len(self.model_inputs), 1)
        self.assertIn("Implemented a Rust compiler pass.", self.model_inputs[0]["evidence"][0]["excerpt"])
        self.assertIn("impl OptimizationPass", self.model_inputs[0]["evidence"][1]["excerpt"])
        self.assertFalse(any("must-not-fetch" in path for _, path in self.requests))
        with self.control.cursor() as cur:
            cur.execute("SELECT findings::text FROM employer_applications WHERE application_id=%s", (attributed,))
            stored = cur.fetchone()[0]
            self.assertNotIn("Never store this fixture name", stored)
            self.assertNotIn("Implemented a Rust compiler pass.", stored)
            self.assertIn("a Rust compiler pass", stored)
        recruiter.locator("#source").select_option("referral")
        expect(recruiter.locator("article")).to_have_count(1)
        expect(card).to_be_visible()
        self.assertTrue(recruiter.evaluate("document.documentElement.scrollWidth <= innerWidth"))
        card.get_by_label("Evidence assessment").select_option("supported")
        card.get_by_label("Review minutes").fill("8")
        self.write(card.get_by_role("button", name="Save assessment"), "/api/employers")
        expect(recruiter.locator("#review-metrics")).to_contain_text("Median review 8 min")

        actual = datetime.now(timezone.utc).date().isoformat()
        start = {"application_id": attributed, "actual_start": actual, "attested": True}
        self.employer_post(recruiter, org, "confirm-start", 400, **start)
        self.employer_post(recruiter, org, "confirm-start", 400, **{**start, "application_id": organic})
        self.write(panel.locator(".employerCommissions"), "/api/admin/orgs/commissions")
        expect(panel.locator(".employerLedger")).to_have_text("No confirmed starts.")
        self.records[attributed]["status"] = "Hired"
        self.write(panel.locator(".employerRemoveLink"), "/api/admin/orgs/apply-link")
        fallback = candidate.request.get(f"{self.base}/go/{self.indexed}?s=email", max_redirects=0)
        self.assertEqual(fallback.headers["location"], self.careers + "?utm_source=employed-all")
        self.write(panel.locator(".employerRemoveTarget"), "/api/admin/orgs/apply-link")
        fallback = candidate.request.get(f"{self.base}/go/{self.indexed}?s=email", max_redirects=0)
        self.assertEqual(fallback.headers["location"], self.careers)
        after_stop = self.application(self.source)
        self.sync(recruiter)
        recruiter.locator("#source").select_option("all")
        expect(recruiter.locator("article").filter(has_text=after_stop)).not_to_contain_text("Verified Employed referral")
        recruiter.locator("#source").select_option("referral")
        expect(recruiter.locator("article")).to_have_count(1)
        self.assertEqual(len(self.model_inputs), 1)

        analyst = self.new_page()
        self.sign_in(analyst, "analyst", "SSO")
        expect(analyst.locator("#title")).to_have_text("Fixture Labs")
        expect(analyst.locator("#workspaces a")).to_have_count(1)
        expect(analyst.get_by_role("button", name="Confirm start")).to_have_count(0)
        self.employer_post(analyst, org, "confirm-start", 403, **start)
        self.employer_post(recruiter, org, "confirm-start", 400, **{**start, "attested": False})
        tomorrow = (datetime.now(timezone.utc).date() + timedelta(days=1)).isoformat()
        self.employer_post(recruiter, org, "confirm-start", 400, **{**start, "actual_start": tomorrow})
        self.records[attributed]["source"] = None
        self.employer_post(recruiter, org, "confirm-start", 400, **start)
        self.records[attributed]["source"] = {"id": self.source}
        card.get_by_label("Actual start date").fill(actual)
        card.get_by_label("I confirm this person started work on this date").check()
        self.write(card.get_by_role("button", name="Confirm start"), "/api/employers")
        expect(card).to_contain_text(f"Confirmed start {actual} · payable")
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
        recruiter.reload()
        expect(card).to_contain_text(f"Confirmed start {actual} · settled")


if __name__ == "__main__":
    unittest.main()
