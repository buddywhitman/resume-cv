"""Referral and workspace regressions for the Ashby pilot."""

import json
import os
import sys
import unittest
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import Mock, patch
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).parent.parent))

import employer_pilot as pilot
import employer_queue as queue
import organizations as orgs


@contextmanager
def pilot_db():
    dsn = os.environ.get("EMPLOYER_PILOT_TEST_DSN")
    if not dsn:
        raise unittest.SkipTest("Set EMPLOYER_PILOT_TEST_DSN to run the PostgreSQL pilot regression")
    import psycopg2
    from psycopg2 import sql

    conn = psycopg2.connect(dsn)
    schema = "test_employer_" + uuid4().hex
    try:
        with conn.cursor() as cur:
            cur.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
            cur.execute(sql.SQL("SET search_path TO {}").format(sql.Identifier(schema)))
            cur.execute(orgs.SCHEMA_SQL)
            cur.execute(pilot.SCHEMA_SQL)
            cur.execute("CREATE TABLE jobs (id BIGINT PRIMARY KEY, url TEXT NOT NULL, target_id BIGINT)")
            cur.execute("CREATE TABLE users (clerk_id TEXT, is_suspended BOOLEAN, suspended_until TIMESTAMPTZ)")
        conn.commit()
        yield conn
    finally:
        conn.rollback()
        with conn.cursor() as cur:
            cur.execute(sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(sql.Identifier(schema)))
        conn.commit()
        conn.close()


class TestEmployerPilot(unittest.TestCase):
    def test_frappe_click_binds_once_and_rejects_mismatched_evidence(self):
        from urllib.parse import parse_qs, urlsplit

        w = Workspace(self, people=0)
        seat = w.seats["org_admin"]
        role = "frappe:HR-OPN-2026-0001"
        pilot.save_role(w.conn, w.org, {"ashby_job_id": role, "title": "Engineer", "rules": []})
        dest = "https://careers.example.org/job_application/new?job_title=HR-OPN-2026-0001&source=Pilot"
        with w.conn.cursor() as cur:
            cur.execute("""INSERT INTO employer_apply_links
                           (job_id,org_id,url,ashby_job_id,ashby_posting_id,source_id,verified_at,
                            fee_minor,currency,terms_ref)
                           VALUES (1,%s,%s,%s,%s,'Pilot',NOW(),500,'USD','test')""",
                        (w.org, dest, role, role))
            assert pilot.frappe_destination(cur, 2, dest, 7) == dest
            url = pilot.frappe_destination(cur, 1, dest, 8)
            token = parse_qs(urlsplit(url).query)[pilot.CLICK_FIELD][0]
            assert pilot.frappe_destination(cur, 1, url, 9) == url
            cur.execute("SELECT clicked_at, digest FROM employer_frappe_clicks WHERE event_id=8")
            clicked, digest = cur.fetchone()
            assert digest != token
        w.conn.commit()

        def applicant(n, receipt=token, delta=0, source="Pilot"):
            return pilot._frappe_record({
                "name": f"HR-APP-2026-{n}", "job_title": role[7:], "source": source,
                "creation": (clicked + timedelta(seconds=delta)).isoformat(),
                "status": "Accepted", pilot.CLICK_FIELD: receipt
            }, timezone.utc, {"evidence_field": "", "rules": []})

        first = applicant(1)
        batch = [applicant(2, delta=1), first, applicant(3, None), applicant(4, "f"*32),
                 applicant(5, delta=-1), applicant(6, delta=8*86400), applicant(7, source="Organic")]
        with patch.object(pilot, "_frappe_batch", return_value=(batch, False)):
            for _ in range(2):
                pilot.sync_role(w.conn, seat, role)
        with w.conn.cursor() as cur:
            cur.execute("SELECT application_id FROM employer_applications WHERE referral_verified")
            assert cur.fetchall() == [(first["id"],)]
            assert not pilot._click_matches(cur, w.org + 1, first, clicked)
            assert not pilot._click_matches(cur, w.org, dict(first, jobId="frappe:other"), clicked)
            assert not pilot._click_matches(cur, w.org, applicant(1, delta=8*86400), clicked + timedelta(days=8))
            assert not pilot._click_matches(cur, w.org, first, clicked - timedelta(seconds=1))
        w.conn.commit()

    def test_frappe_loopback_requires_beta_opt_in(self):
        key = "synthetic"
        config = {key: {"origin": "http://127.0.0.1:18121", "careers_origin": "https://careers.example.org",
                        "token": "test:key", "timezone": "UTC"}}
        with patch.dict(os.environ, {"EMPLOYER_FRAPPE_CONNECTIONS": json.dumps(config),
                                    "EMPLOYER_FRAPPE_BETA_LOOPBACK": "1", "APP_CHANNEL": "beta"}):
            assert pilot._frappe_connection(key)[0] == config[key]["origin"]
            assert pilot._frappe_connection(key, for_careers=True)[0] == config[key]["careers_origin"]
            with patch.dict(os.environ, {"APP_CHANNEL": "production"}), self.assertRaises(ValueError):
                pilot._frappe_connection(key)
            with patch.dict(os.environ, {"EMPLOYER_FRAPPE_BETA_LOOPBACK": "0"}), self.assertRaises(ValueError):
                pilot._frappe_connection(key)

    def test_the_model_path_is_gone(self):
        assert not [name for name in dir(pilot) if "model" in name.lower()]

    def test_applicant_links_are_kept_as_typed_and_never_opened(self):
        typed = "https://github.com/ada/engine, http://ada.example/notes. javascript:alert(1) https://localhost/x"
        assert pilot.shared_links(typed) == ["https://github.com/ada/engine", "http://ada.example/notes"]
        assert pilot.shared_links(None) == []

    def test_evidence_status_never_reads_a_failure_as_an_absence(self):
        asked = {"evidence_field": "proof"}
        assert pilot.evidence_status({"input_links": ["https://a.example"]}, asked) == "links"
        assert pilot.evidence_status({"input_links": []}, asked) == "none"
        assert pilot.evidence_status({"input_links": []}, {"evidence_field": ""}) == "not_asked"
        assert pilot.evidence_status({"input_links": [], "form_unavailable": True}, asked) == "unreadable"

    def test_a_form_that_does_not_load_is_unreadable_not_unanswered(self):
        policy = {"rules": [{"id": "x", "label": "Work authorisation", "allowed": ["yes"]}], "evidence_field": "proof"}
        with patch.object(pilot, "_application_info", side_effect=pilot.ProviderError("down")):
            checks, links, unavailable = pilot._application_inputs(
                "org", str(uuid4()), {"id": str(uuid4())}, policy, {}, policy, False)
        assert (checks[0]["status"], links, unavailable) == ("unreadable", [], True)

    def test_fingerprint_says_unchecked_when_the_provider_fails(self):
        links = ["https://github.com/ada", "https://github.com/ada/engine", "https://github.com/up/lib/pull/4"]
        with patch.object(pilot, "_github", side_effect=pilot.ProviderError("rate limited")):
            facts = pilot.fingerprint(links, [7])
        assert [fact["status"] for fact in facts] == ["unchecked"] * 3
        assert not any(fact.get("theirs") for fact in facts)

    def test_a_pull_request_is_theirs_only_by_numeric_author_id(self):
        pull = {"merged_at": "2025-06-07T00:00:00Z", "user": {"login": "ada", "id": 7}, "title": "Bound the queue"}
        link = ["https://github.com/up/lib/pull/4"]
        with patch.object(pilot, "_github", return_value=pull):
            assert pilot.fingerprint(link, [7])[0]["theirs"] is True
            assert pilot.fingerprint(link, [8])[0]["theirs"] is False   # same login, another account
            assert pilot.fingerprint(link)[0]["theirs"] is False
            assert "created_at" not in pilot.fingerprint(["https://github.com/ada"], [7])[0]

    def test_old_fetched_work_is_cleared_and_the_migration_runs_twice(self):
        conn = self.enterContext(pilot_db())
        job, app = str(uuid4()), str(uuid4())
        old = {"eligibility": [], "input_links": ["https://github.com/ada"], "evidence": [{"kind": "x"}],
               "model": [{"support": "supported"}], "model_attempted": True, "criteria": ["Rust"],
               "ats_updated_at": "2026-12-01"}
        with conn.cursor() as cur:
            cur.execute("INSERT INTO organizations (org_key,name) VALUES ('o','O') RETURNING id")
            org = cur.fetchone()[0]
            cur.execute("INSERT INTO employer_roles (org_id,ashby_job_id,title,policy) VALUES (%s,%s,'E',%s)",
                        (org, job, json.dumps({"rules": [], "evidence_field": "", "model_enabled": True})))
            cur.execute("""INSERT INTO employer_applications (org_id,ashby_job_id,application_id,ats_status,findings)
                           VALUES (%s,%s,%s,'Active',%s)""", (org, job, app, json.dumps(old)))
            for _ in range(2):
                cur.execute(pilot.SCHEMA_SQL)
                cur.execute("SELECT findings FROM employer_applications")
                assert cur.fetchone()[0] == {"eligibility": [], "input_links": ["https://github.com/ada"]}
                cur.execute("SELECT policy FROM employer_roles")
                assert "model_enabled" not in cur.fetchone()[0]

    def test_missing_answers(self):
        rule = {"id": "eligible", "label": "Work authorisation", "allowed": ["yes"]}
        assert pilot.eligibility({}, [rule])[0]["status"] == "unknown"
        assert pilot.eligibility({"eligible": "no"}, [rule])[0]["status"] == "review"
        assert pilot.eligibility({"eligible": " YES "}, [rule])[0]["status"] == "meets"

    def test_org_grants_and_confirmed_referral_lifecycle(self):
        import dashboard

        conn = self.enterContext(pilot_db())
        self.enterContext(patch.object(dashboard, "db_pool", Mock(getconn=Mock(return_value=conn))))
        handler = Mock()
        handler.headers = {}
        dispatch = dashboard.DashboardHandler._employer_request
        dispatch(handler, "/api/workspaces", {})
        assert handler.send_json.call_args.args[1] == 401
        handler.headers = {"Authorization": "Bearer local-fixture"}
        self.enterContext(patch.object(dashboard, "verify_clerk_session_token",
                            lambda token: {"sub": "user_registered"} if token == "local-fixture" else None))
        self.enterContext(patch.object(dashboard, "verified_email_for", lambda cur, actor: email))
        self.enterContext(patch.object(dashboard, "job_liveness_gate", lambda *a: {"state": "active"}))
        org, other = "org_test_employer", "org_test_university"
        ashby_job, source, positive, negative, application, candidate = [str(uuid4()) for _ in range(6)]
        posting = str(uuid4())
        url = "https://jobs.ashbyhq.com/test-board/" + posting
        email = "reviewer@example.com"
        with conn.cursor() as cur:
            cur.execute("INSERT INTO organizations (org_key,name,workspaces) VALUES (%s,'Company',%s) RETURNING id",
                        (org, ["employers", "quant"]))
            org_id = cur.fetchone()[0]
            cur.execute("INSERT INTO organizations (org_key,name,workspaces) VALUES (%s,'University',%s)",
                        (other, ["edu"]))
            cur.execute("INSERT INTO jobs (id,url) VALUES (1,%s)", (url,))
        conn.commit()
        orgs.set_workspaces(conn, org, ["employers", "quant"])
        with self.assertRaisesRegex(ValueError, "enabled workspace"):
            orgs.set_audience(conn, org, "university")
        conn.rollback()
        assert orgs.set_audience(conn, org, "public_markets")
        orgs.add_seat(conn, org, email, "org_admin", invited_by="ops", workspaces=["employers", "quant"])
        orgs.add_seat(conn, other, email, "analyst", invited_by="ops", workspaces=["edu"])
        dispatch(handler, "/api/workspaces", {})
        seats = handler.send_json.call_args.args[0]["organizations"]
        dispatch(handler, "/api/employers", {"org_key": other})
        assert handler.send_json.call_args.args[1] == 403
        dispatch(handler, "/api/employers", {"org_key": org})
        assert handler.send_json.call_args.args[0]["rows"] == []
        assert {seat["org_key"]: seat["workspaces"] for seat in seats} == {
            org: ["employers", "quant"], other: ["edu"]}
        seat = orgs.membership_for(conn, "user_registered", org_key=org)
        assert not orgs.memberships_for(conn, "unregistered", email)

        pilot.save_role(conn, org_id, {"ashby_job_id": ashby_job, "title": "Engineer"})
        now = datetime.now(timezone.utc)
        records = {
            key: {"id": key, "jobId": ashby_job, "createdAt": (now - timedelta(hours=1)).isoformat(),
                  "source": {"id": source_id}, "candidate": {"id": candidate}, "status": status,
                  "appliedViaJobPostingId": posting}
            for key, source_id, status in [
                (positive, source, "Active"), (negative, None, "Active"), (application, source, "Active")
            ]
        }

        def fake_ashby(org_key, endpoint, body):
            assert org_key == org
            if endpoint == "application.list":
                assert body["jobId"] == ashby_job
                return {"results": [{k: v for k, v in record.items() if k != "appliedViaJobPostingId"}
                                    for record in records.values()]}
            return {"results": records[body["applicationId"]]}

        self.enterContext(patch.object(pilot, "_ashby", fake_ashby))
        link = {"job_id": 1, "url": url + "?utm_source=pilot", "ashby_job_id": ashby_job,
                "source_id": source, "fee_minor": 90000, "currency": "USD", "terms_ref": "pilot-eg",
                "positive_app": positive, "negative_app": negative}
        pilot.save_link(conn, org, "ops", link)
        dashboard.DashboardHandler._handle_go(handler, "1", {"s": ["feed"]})
        handler.send_header.assert_any_call("Location", link["url"])
        with conn.cursor() as cur:
            cur.execute("UPDATE employer_apply_links SET verified_at=NOW()-INTERVAL '25 minutes'")
        conn.commit()
        records[application]["createdAt"] = (now - timedelta(minutes=20)).isoformat()
        pilot.sync_role(conn, seat, ashby_job)
        rows = queue.queue(conn, seat, {"role": ashby_job})["rows"]
        assert {row["id"] for row in rows if row["referral"]} == {application}
        with self.assertRaisesRegex(ValueError, "not open here"):
            queue.queue(conn, {**seat, "org_id": org_id + 1}, {"role": ashby_job})
        with self.assertRaisesRegex(ValueError, "no longer here"):
            queue.decide(conn, {**seat, "org_id": org_id + 1}, {"application_id": application, "kind": "meet"})

        start = {"application_id": application, "actual_start": date.today().isoformat(), "attested": True}
        with self.assertRaisesRegex(ValueError, "does not show"):
            pilot.confirm_start(conn, seat, email, start)
        assert pilot.settlement(conn, org) == []
        records[application]["status"] = "Hired"
        with self.assertRaisesRegex(ValueError, "Attest"):
            pilot.confirm_start(conn, seat, email, {**start, "attested": False})
        dispatch(handler, "/api/employers", {"org_key": org, "action": "confirm-start", **start}, write=True)
        assert handler.send_json.call_args.args[0] == {"ok": True}
        pilot.confirm_start(conn, seat, email, start)
        assert [row["state"] for row in pilot.settlement(conn, org)] == ["payable"]
        assert not pilot.settlement(conn, other)
        with self.assertRaisesRegex(ValueError, "invoice"):
            pilot.settlement(conn, org, {"application_id": application, "state": "settled"})
        paid = pilot.settlement(conn, org, {"application_id": application, "state": "settled", "invoice_ref": "INV-1"})
        assert [(row["state"], row["fee_minor"], row["invoice_ref"]) for row in paid] == [("settled", 90000, "INV-1")]


RULE = {"id": "loc", "label": "Location", "type": "ValueSelect", "allowed": ["blr"], "options": [["blr", "Bengaluru"], ["x", "Other"]]}


class Workspace:
    """One organisation, one role and a fake ATS that also checks no transaction is open while it is read."""

    def __init__(self, case, people=3, policy=None):
        self.conn = case.enterContext(pilot_db())
        self.key, self.job = "org_" + uuid4().hex[:8], str(uuid4())
        with self.conn.cursor() as cur:
            cur.execute("INSERT INTO organizations (org_key,name,workspaces) VALUES (%s,'Fixture',%s) RETURNING id",
                        (self.key, ["employers"]))
            self.org = cur.fetchone()[0]
        self.seats = {}
        for role in ("org_admin", "analyst", "viewer"):
            self.seats[role] = self.seat(role)
        self.conn.commit()
        self.capped = self.down = False
        self.changed = None         # ids an incremental read returns; None = tokens are refused
        self.bodies = []
        self.calls = []
        self.records = {}
        for i in range(people):
            self.add(hours=10 * (i + 1))
        case.enterContext(patch.object(pilot, "_ashby", self.ashby))
        case.enterContext(patch.dict(pilot._LIVE, {}, clear=True))
        pilot.save_role(self.conn, self.org, {"ashby_job_id": self.job, "title": "Engineer", "rules": [RULE],
                                              "evidence_field": "proof", **(policy or {})})

    def seat(self, role, email=None):
        email = email or f"{role}@fixture.invalid"
        with self.conn.cursor() as cur:
            cur.execute("""INSERT INTO organization_members (org_id,email,clerk_id,role,workspaces,invited_by)
                           VALUES (%s,%s,%s,%s,%s,'ops') RETURNING id""",
                        (self.org, email, "user_" + email, role, ["employers"]))
            return {"org_id": self.org, "org_key": self.key, "name": "Fixture", "role": role, "email": email,
                    "member_id": cur.fetchone()[0]}

    def add(self, hours=1, loc="blr", status="Active", stage="Application Review", proof=""):
        app = str(uuid4())
        stamp = (datetime.now(timezone.utc) - timedelta(hours=hours)).isoformat()
        self.records[app] = {"id": app, "job": {"id": self.job}, "createdAt": stamp, "updatedAt": stamp,
                             "status": status, "currentInterviewStage": {"title": stage}, "source": None,
                             "candidate": {"id": str(uuid4()), "name": "Never Stored"},
                             "applicationFormSubmissions": [{"submittedValues": {"loc": loc, "proof": proof}}]}
        return app

    def ashby(self, org_key, endpoint, body):
        assert self.conn.info.transaction_status == 0, "a transaction is open during a provider call"
        self.calls.append(endpoint)
        self.bodies.append(body)
        if self.down:
            raise pilot.ProviderError("down")
        if endpoint == "job.list":
            return {"results": [{"id": self.job, "title": "Engineer", "status": "Open"}], "moreDataAvailable": False}
        if endpoint == "job.info":
            return {"results": {"id": self.job, "jobPostingIds": ["p1"]}}
        if endpoint == "jobPosting.info":
            field = lambda path, kind, title, options=(): {"field": {
                "path": path, "type": kind, "title": title, "selectableValues": [
                    {"value": v, "label": label} for v, label in options]}}
            return {"results": {"applicationFormDefinition": {"sections": [{"fields": [
                field("_systemfield_name", "String", "Name"), field("cv", "File", "CV"),
                field("loc", "ValueSelect", "Where?", [("blr", "Bengaluru"), ("x", "Other")]),
                field("auth", "Boolean", "Authorised?"), field("why", "LongText", "Why us?")]}]}}}
        if endpoint == "application.list" and body.get("syncToken"):
            if self.changed is None:
                raise pilot.ProviderError("sync_token_expired")
            return {"results": [self.records[app] for app in self.changed], "moreDataAvailable": False, "syncToken": "t2"}
        if endpoint == "application.list":
            return {"results": [{k: v for k, v in r.items() if k != "applicationFormSubmissions"}
                                for r in self.records.values()],
                    "moreDataAvailable": self.capped, "nextCursor": str(len(self.calls)), "syncToken": "t1"}
        if endpoint == "candidate.info":
            return {"results": {"profileUrl": "https://app.ashbyhq.com/candidates/" + body["id"]}}
        return {"results": self.records[body["applicationId"]]}

    def sync(self):
        return pilot.sync_role(self.conn, self.seats["org_admin"], self.job)

    def view(self, seat="analyst", **fields):
        return queue.read(self.conn, self.seats[seat], fields)

    def decide(self, app, kind, role="analyst", **fields):
        return queue.write(self.conn, self.seats[role], "actor", {"action": "decide", "application_id": app,
                                                                  "kind": kind, **fields}, None)

    def rows(self, sql, args=()):
        with self.conn.cursor() as cur:
            cur.execute(sql, args)
            found = cur.fetchall()
        self.conn.commit()
        return found


class TestTeam(unittest.TestCase):
    def test_matrix(self):
        reads = {"queue", "applicant", "names", "answers", "ats"}
        edit = reads | {"ask-evidence", "decide"}
        rights = {"org_admin": edit | {"start", "confirm-start", "setup", "team", "set-access", "form",
                                       "preview-role", "save-role", "sync", "export"},
                  "analyst": edit, "viewer": reads, "compliance": reads | {"export"}, "talent_lead": edit,
                  "hiring_manager": reads | {"decide"}, "recruiter": edit, "interviewer": reads | {"interview"}}
        self.assertEqual(set(rights), set(queue.PERMISSIONS))
        for name, allowed in rights.items():
            assigned = name in ("hiring_manager", "recruiter", "interviewer")
            seat = {"role": "viewer", "scope": "assigned" if assigned else name, "duties": {"job": name}}
            for action in set.union(*rights.values()) | {"unknown"}:
                with self.subTest(name=name, action=action):
                    self.assertEqual(queue.can(seat, action, "job"), action in allowed)
                    self.assertEqual(queue.can(seat, action, "other"), not assigned and action in allowed)

    def test_job_boundary(self):
        w = Workspace(self)
        w.sync()
        app = next(iter(w.records))
        other = str(uuid4())
        pilot.save_role(w.conn, w.org, {"ashby_job_id": other, "title": "Other", "rules": [RULE]})
        self.assertTrue(w.view()["can_decide"])
        members = w.view("org_admin", view="team")["members"]
        self.assertEqual(next(p["scope"] for p in members if p["role"] == "analyst"), "original")
        fields = {"action": "set-access", "member": w.seats["analyst"]["member_id"],
                  "scope": "assigned", "duties": {other: "hiring_manager"}}
        with self.assertRaises(PermissionError):
            queue.write(w.conn, w.seats["analyst"], "actor", fields, None)
        queue.write(w.conn, w.seats["org_admin"], "actor", fields, None)
        self.assertNotIn(w.job, json.dumps(w.view(), default=str))
        self.assertEqual(w.view(view="names", ids=app), {"names": {}})
        for view in ("queue", "applicant", "answers", "ats", "team", "start", "export"):
            with self.subTest(view=view), self.assertRaises(PermissionError):
                w.view(view=view, app=app, role=w.job)
        with self.assertRaises(PermissionError):
            queue.write(w.conn, w.seats["analyst"], "actor",
                        {"action": "decide", "application_id": app, "kind": "meet"}, None)
        for scope in ("original", "talent_lead", "compliance"):
            queue.write(w.conn, w.seats["org_admin"], "actor", dict(fields, scope=scope, duties={}), None)
            with self.assertRaises(PermissionError):
                w.view(view="start", app=app)
            for view in ["queue", "applicant"] + (["export"] if scope == "compliance" else []):
                self.assertNotRegex(json.dumps(w.view(view=view, app=app), default=str), "commission|invoice|actual_start")

    def test_blind_debrief(self):
        w = Workspace(self)
        w.sync()
        app = next(iter(w.records))
        for who in ("analyst", "viewer"):
            queue.write(w.conn, w.seats["org_admin"], "actor",
                        {"action": "set-access", "member": w.seats[who]["member_id"], "scope": "assigned",
                         "duties": {w.job: "interviewer"}}, None)
        prompts = set()
        for who in ("analyst", "viewer"):
            record = w.view(who, view="applicant", app=app)
            self.assertNotIn("first finding", json.dumps(record, default=str))
            self.assertEqual(record["panel"]["notes"], [])
            questions = record["panel"]["questions"]
            self.assertTrue(prompts.isdisjoint(questions))
            prompts.update(questions)
            fields = {"action": "interview", "application_id": app, "questions": questions,
                      "note": "first finding" if who == "analyst" else "another finding"}
            queue.write(w.conn, w.seats[who], "actor", fields, None)
            with self.assertRaises(ValueError):
                queue.write(w.conn, w.seats[who], "actor", fields, None)
        self.assertEqual(len(w.view(view="applicant", app=app)["panel"]["notes"]), 2)
        self.assertEqual(len(w.view("org_admin", view="export", app=app)["interviews"]), 2)


class TestQueue(unittest.TestCase):
    def test_the_order_is_the_wait_and_never_the_evidence(self):
        w = Workspace(self, people=30)
        w.sync()
        first = [row["id"] for row in w.view()["rows"]]
        expected = sorted(w.records, key=lambda app: w.records[app]["createdAt"])
        self.assertEqual(first, expected[:25])
        self.assertEqual([row["id"] for row in w.view(page="2")["rows"]], expected[25:])
        import random
        with w.conn.cursor() as cur:
            for app in w.records:
                cur.execute("UPDATE employer_applications SET findings=%s WHERE application_id=%s", (json.dumps({
                    "eligibility": [{"criterion": "Location", "status": random.choice(["meets", "review", "unknown"])}],
                    "input_links": ["https://a.example"] * random.randint(0, 5)}), app))
        w.conn.commit()
        self.assertEqual([row["id"] for row in w.view()["rows"]], first)

    def test_it_opens_on_the_role_with_the_longest_wait(self):
        w = Workspace(self, people=1)
        pilot.save_role(w.conn, w.org, {"ashby_job_id": str(uuid4()), "title": "A role nobody applied to"})
        w.sync()
        self.assertEqual(w.view()["role"], w.job)

    def test_filters_and_what_removing_one_would_release(self):
        w = Workspace(self, people=2)
        checked, archived, linked = w.add(loc="x"), w.add(status="Archived"), w.add(proof="https://a.example/x", hours=200)
        w.sync()
        ids = lambda **f: {row["id"] for row in w.view(**f)["rows"]}
        self.assertNotIn(archived, ids())
        self.assertIn(archived, ids(active="all"))
        self.assertEqual(ids(req="review"), {checked})
        self.assertEqual(ids(evidence="links"), {linked})
        self.assertEqual(ids(waiting="7"), {linked})
        none = w.view(req="review", waiting="7")
        self.assertEqual((none["total"], none["rows"]), (0, []))
        self.assertEqual({item["filter"]: item["people"] for item in none["relax"]},
                         {"active": 0, "decision": 0, "req": 1, "waiting": 1})
        with self.assertRaises(ValueError):
            w.view(req="best")

    def test_five_hundred_applicants_fit_in_60_kb_and_no_name_is_stored_or_sent(self):
        w = Workspace(self, people=500)
        w.sync()
        import dashboard
        body = json.dumps(w.view(), default=str).encode()
        self.assertLess(len(body), 60_000)
        self.assertNotIn(b"Never Stored", body)
        dump = w.rows("SELECT row_to_json(a)::text FROM employer_applications a")
        self.assertFalse([row for row in dump if "Never Stored" in row[0]])

    def test_names_are_read_live_and_only_for_this_organisation(self):
        w = Workspace(self, people=2)
        w.sync()
        pilot._LIVE.clear()
        app = next(iter(w.records))
        self.assertEqual(w.view(view="names", ids=app), {"names": {app: "Never Stored"}})
        other = {**w.seats["analyst"], "org_id": w.org + 1}
        self.assertEqual(queue.read(w.conn, other, {"view": "names", "ids": app}), {"names": {}})
        with patch.object(pilot.time, "monotonic", return_value=pilot.time.monotonic() + pilot.LIVE_SECONDS + 1):
            self.assertEqual(pilot.held_live(w.key, app), {})


class TestSetup(unittest.TestCase):
    """Setting a role up without ids or JSON, and the scheduled sync."""

    def test_multi_select_matches_any_accepted_option_and_free_text_never_fails(self):
        rule = {**RULE, "allowed": ["blr", "pune"]}
        status = lambda answer, r=rule: pilot.eligibility({"loc": answer}, [r])[0]["status"]
        self.assertEqual(status(["x", "Pune"]), "meets")
        self.assertEqual(status({"value": ["x"]}), "review")
        self.assertEqual(status([]), "unknown")
        text = pilot._rules([{"id": "loc", "label": "Where", "type": "LongText", "allowed": ["yes"]}])[0]
        self.assertEqual(status("Yes, Bengaluru", text), "read")
        self.assertEqual(pilot.answer_words(["blr"], RULE), "Bengaluru")

    def test_the_form_is_offered_as_questions_without_contact_details_or_files(self):
        w = Workspace(self, people=0)
        found = queue.read(w.conn, w.seats["org_admin"], {"view": "form", "role": w.job})
        self.assertEqual([q["id"] for q in found["questions"]], ["loc", "auth", "why"])
        self.assertEqual(found["questions"][1]["options"], [["true", "Yes"], ["false", "No"]])
        self.assertEqual(found["policy"]["rules"][0]["id"], "loc")
        with patch.object(pilot, "connections", return_value=["ashby"]):
            roles = w.view("org_admin", view="setup")["roles"]
        self.assertEqual([(r["title"], r["state"]) for r in roles], [("Engineer", "open")])
        with self.assertRaises(PermissionError):
            w.view("analyst", view="setup")

    def test_mistakes_name_their_field(self):
        w = Workspace(self, people=0)
        good = {"ashby_job_id": w.job, "title": "Engineer", "rules": []}
        for change, field in (({"ashby_job_id": "", "title": ""}, "role"),
                              ({"rules": [{**RULE, "allowed": []}]}, "rule:loc"),
                              ({"rules": [{**RULE, "label": " "}]}, "rule:loc"),
                              ({"reasons": []}, "reasons"), ({"retention_days": 0}, "retention_days")):
            with self.subTest(field), self.assertRaises(pilot.FieldError) as caught:
                pilot.save_role(w.conn, w.org, {**good, **change})
            self.assertEqual(caught.exception.field, field)

    def test_the_preview_says_what_the_next_sync_says(self):
        w = Workspace(self, people=5)
        for loc in ("x", "", ["x", "blr"]):
            w.add(loc=loc)
        shown = queue.write(w.conn, w.seats["org_admin"], "actor",
                            {"action": "preview-role", "ashby_job_id": w.job, "rules": [RULE]}, None)
        self.assertEqual(w.rows("SELECT count(*) FROM employer_applications"), [(0,)])
        w.sync()
        counts = {}
        for (checks,) in w.rows("SELECT findings->'eligibility' FROM employer_applications"):
            counts[checks[0]["status"]] = counts.get(checks[0]["status"], 0) + 1
        self.assertEqual((shown["people"], shown["rules"][0]["counts"]), (8, counts))
        self.assertEqual(counts, {"meets": 6, "review": 1, "unknown": 1})

    def test_a_scheduled_sync_reads_only_what_changed_and_removes_nobody(self):
        w = Workspace(self, people=3)
        w.sync()
        seat = w.seats["org_admin"]
        new, gone = w.add(), next(iter(w.records))
        del w.records[gone]
        w.changed = [new]
        for _ in range(3):
            pilot.sync_role(w.conn, seat, w.job, full=False)
        self.assertEqual(w.bodies[-1].get("syncToken") or w.bodies[-2].get("syncToken"), "t2")
        self.assertEqual(w.rows("SELECT count(*),max(missing_syncs) FROM employer_applications"), [(4, 0)])
        w.changed = None                                             # refused token: read everyone instead
        pilot.sync_role(w.conn, seat, w.job, full=False)
        self.assertEqual(w.rows("SELECT max(missing_syncs) FROM employer_applications"), [(1,)])
        w.changed = []
        w.rows("UPDATE employer_roles SET full_sync_at=NOW()-INTERVAL '25 hours' RETURNING 1")
        pilot.sync_role(w.conn, seat, w.job, full=False)             # and once a day anyway
        self.assertEqual(w.rows("SELECT count(*) FROM employer_applications WHERE application_id=%s", (gone,)), [(0,)])

    def test_new_rules_reach_everyone_at_the_next_scheduled_sync(self):
        w = Workspace(self, people=2)
        w.sync()
        w.changed = []
        pilot.save_role(w.conn, w.org, {"ashby_job_id": w.job, "title": "Engineer", "rules": [{**RULE, "allowed": ["x"]}]})
        pilot.sync_role(w.conn, w.seats["org_admin"], w.job, full=False)
        self.assertEqual(w.view(req="review")["total"], 2)

    def test_due_roles_are_synced_every_thirty_minutes_and_a_restart_frees_a_stuck_one(self):
        w = Workspace(self, people=1)
        with patch.object(pilot, "connections", return_value=["ashby"]):
            self.assertEqual((pilot.sync_due(w.conn), pilot.sync_due(w.conn)), (1, 0))
            w.rows("UPDATE employer_roles SET sync_started=NOW()-INTERVAL '31 minutes' RETURNING 1")
            self.assertEqual(pilot.sync_due(w.conn), 1)
            self.assertEqual(w.rows("SELECT sync_state FROM employer_roles"), [("complete",)])
            w.rows("UPDATE employer_roles SET sync_state='running',sync_started=NOW() RETURNING 1")
            self.assertIsNone(pilot._claim_sync(w.conn, w.org, w.job))
            self.assertEqual(pilot.reset_syncs(w.conn), 1)
            self.assertIsNotNone(pilot._claim_sync(w.conn, w.org, w.job))
        w.rows("UPDATE organizations SET created_at=NOW()-INTERVAL '400 days' RETURNING 1")
        w.rows("UPDATE employer_roles SET sync_started=NULL,sync_state=NULL RETURNING 1")
        with patch.object(pilot, "connections", return_value=["ashby"]):
            self.assertEqual(pilot.sync_due(w.conn), 0)              # a finished pilot is not read any more


class TestRecord(unittest.TestCase):
    """Append-only decisions, who opened what, retention and removal."""

    def test_each_change_of_mind_is_a_new_row(self):
        w = Workspace(self)
        w.sync()
        app = next(iter(w.records))
        w.decide(app, "meet")
        w.decide(app, "hold", note="Ask about notice")
        last = w.decide(app, "decline", reason=pilot.DEFAULT_REASONS[0])
        rows = w.rows("SELECT kind,at FROM employer_decisions ORDER BY id")
        self.assertEqual([kind for kind, _ in rows], ["meet", "hold", "decline"])
        self.assertEqual(len({at for _, at in rows}), 3)
        self.assertNotIn(app, {row["id"] for row in w.view()["rows"]})
        self.assertEqual(w.view(decision="decline")["rows"][0]["id"], app)
        w.decide(app, "undo", undoes=last["id"])
        self.assertEqual(w.view(decision="hold")["rows"][0]["id"], app)     # the one before it stands again
        with self.assertRaisesRegex(ValueError, "already undone"):
            w.decide(app, "undo", undoes=last["id"])
        self.assertEqual(len(w.rows("SELECT 1 FROM employer_decisions")), 4)

    def test_declining_needs_a_reason_from_the_role(self):
        w = Workspace(self, policy={"reasons": ["No forklift licence"]})
        w.sync()
        app = next(iter(w.records))
        for reason in (None, "", "Bad vibe"):
            with self.assertRaisesRegex(ValueError, "job-related reason"):
                w.decide(app, "decline", reason=reason)
        w.decide(app, "decline", reason="No forklift licence")

    def test_one_person_at_a_time_and_nothing_is_written_to_the_ats(self):
        w = Workspace(self)
        w.sync()
        apps = list(w.records)
        for many in (apps, ",".join(apps)):
            with self.assertRaises(ValueError):
                w.decide(many, "decline", reason=pilot.DEFAULT_REASONS[0])
        w.decide(apps[0], "decline", reason=pilot.DEFAULT_REASONS[0])
        self.assertEqual({call.split(".")[1] for call in w.calls} - {"list", "info"}, set())
        source = (Path(pilot.__file__).read_text(encoding="utf-8")
                  + Path(queue.__file__).read_text(encoding="utf-8"))
        for write in ("changeStage", "application.update", "application.change", "setStatus"):
            self.assertNotIn(write, source)

    def test_the_log_refuses_update_delete_and_truncate_outside_the_purge(self):
        import psycopg2
        w = Workspace(self)
        w.sync()
        app = next(iter(w.records))
        w.view(view="applicant", app=app)
        w.decide(app, "meet")
        for table in ("employer_decisions", "employer_access_log"):
            for sql in (f"UPDATE {table} SET actor_label='someone else'", f"DELETE FROM {table}", f"TRUNCATE {table}"):
                with self.subTest(sql), self.assertRaisesRegex(psycopg2.Error, "append-only"):
                    w.rows(sql)
                w.conn.rollback()
        w.rows("SELECT employer_purge(%s,%s)", (w.org, [app]))
        self.assertEqual(w.rows("SELECT count(*) FROM employer_decisions"), [(0,)])
        with self.assertRaisesRegex(psycopg2.Error, "append-only"):        # the door closes again behind it
            w.decide(list(w.records)[1], "meet")
            w.rows("DELETE FROM employer_decisions")
        w.conn.rollback()

    def test_the_decision_outlives_the_account_that_made_it(self):
        import account_deletion
        w = Workspace(self)
        w.sync()
        app = next(iter(w.records))
        w.decide(app, "meet")
        with w.conn.cursor() as cur:
            cur.execute("ALTER TABLE users ADD COLUMN IF NOT EXISTS id INTEGER, ADD COLUMN IF NOT EXISTS email TEXT, "
                        "ADD COLUMN IF NOT EXISTS resume_text TEXT")
            account_deletion.delete_data(cur, 1, "user_analyst@fixture.invalid")
        w.conn.commit()
        self.assertEqual(w.rows("SELECT count(*) FROM organization_members WHERE email LIKE 'analyst%%'"), [(0,)])
        seen = w.view("org_admin", view="applicant", app=app)["history"]
        self.assertEqual([(row["kind"], row["actor_label"]) for row in seen], [("meet", "analyst@fixture.invalid")])

    def test_opening_someone_writes_one_row_and_answers_need_it(self):
        w = Workspace(self)
        w.sync()
        app = next(iter(w.records))
        with self.assertRaisesRegex(ValueError, "Open the applicant first"):
            w.view(view="answers", app=app)
        w.view(view="applicant", app=app)
        live = w.view(view="answers", app=app)
        self.assertEqual((live["name"], live["answers"][0]["answer"]), ("Never Stored", "Bengaluru"))
        self.assertTrue(live["ats_url"].startswith("https://app.ashbyhq.com/"))
        logged = w.rows("SELECT actor_label,what,at IS NOT NULL FROM employer_access_log")
        self.assertEqual(logged, [("analyst@fixture.invalid", "open", True)])

    def test_export_holds_the_whole_record_and_is_admin_only(self):
        w = Workspace(self)
        w.sync()
        app = next(iter(w.records))
        w.decide(app, "note", note="Strong on queues")
        with self.assertRaises(PermissionError):
            w.view("analyst", view="export", app=app)
        file = w.view("org_admin", view="export", app=app)
        self.assertEqual(file["decisions"][0]["note"], "Strong on queues")
        self.assertEqual(file["opened_by"][0]["what"], "export")

    def test_viewers_cannot_decide(self):
        w = Workspace(self)
        w.sync()
        with self.assertRaises(PermissionError):
            w.decide(next(iter(w.records)), "meet", role="viewer")

    def test_gone_from_two_complete_syncs_is_removed_and_a_failed_or_capped_one_removes_nobody(self):
        w = Workspace(self)
        w.sync()
        gone, kept = list(w.records)[:2]
        w.decide(gone, "meet")
        del w.records[gone]
        w.sync()
        self.assertEqual(w.rows("SELECT count(*) FROM employer_applications"), [(3,)])
        w.capped = True
        w.sync()
        w.capped, w.down = False, True
        with self.assertRaises(pilot.ProviderError):
            w.sync()
        w.conn.rollback()
        w.down = False
        self.assertEqual(w.rows("SELECT count(*) FROM employer_applications"), [(3,)])
        self.assertEqual(w.sync()["removed"], 1)
        self.assertEqual(w.rows("SELECT count(*) FROM employer_applications WHERE application_id=%s", (gone,)), [(0,)])
        self.assertEqual(w.rows("SELECT count(*) FROM employer_decisions"), [(0,)])
        self.assertEqual(w.rows("SELECT reason,applicants FROM employer_removals"), [("removed from the ATS", 1)])
        self.assertEqual(w.view(view="applicant", app=kept)["id"], kept)

    def test_retention_starts_when_the_role_closes(self):
        w = Workspace(self, policy={"retention_days": 30})
        w.sync()
        role = {"ashby_job_id": w.job, "title": "Engineer", "retention_days": 30, "active": False}
        pilot.save_role(w.conn, w.org, role)
        def run():
            with w.conn.cursor() as cur:
                removed = pilot.purge(cur)
            w.conn.commit()
            return removed
        self.assertEqual(run(), 0)
        w.rows("UPDATE employer_roles SET closed_at=NOW()-INTERVAL '31 days' RETURNING 1")
        self.assertEqual((run(), run()), (3, 0))

    def test_the_median_needs_ten_timed_decisions_and_names_nobody(self):
        w = Workspace(self, people=11)
        w.sync()
        for i, app in enumerate(w.records):
            if i == 10:
                break
            self.assertIsNone(w.view(decision="any")["metrics"]["median_seconds"], i)
            w.view(view="applicant", app=app)
            w.decide(app, "meet")
        metrics = w.view(decision="any")["metrics"]
        self.assertEqual((metrics["decisions"], metrics["median_seconds"]), (10, 0))
        self.assertEqual(set(metrics), {"decisions", "median_seconds"})

    def test_old_assessments_are_carried_over_once(self):
        w = Workspace(self)
        w.sync()
        app = next(iter(w.records))
        w.rows("""CREATE TABLE employer_application_reviews (org_id INT, application_id TEXT, member_id INT,
                  verdict TEXT, minutes INT, reviewed_at TIMESTAMPTZ);
                  INSERT INTO employer_application_reviews VALUES (%s,%s,%s,'mixed',8,'2026-12-01') RETURNING 1""",
               (w.org, app, w.seats["analyst"]["member_id"]))
        for _ in range(2):
            with w.conn.cursor() as cur:
                cur.execute(pilot.SCHEMA_SQL)
            w.conn.commit()
        self.assertEqual(w.rows("SELECT kind,reason,actor_label FROM employer_decisions"),
                         [("assessment", "mixed", "analyst@fixture.invalid")])
