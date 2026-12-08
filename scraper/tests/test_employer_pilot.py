"""Referral and workspace regressions for the Ashby pilot."""

import base64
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
    def test_model_reads_a_bounded_excerpt_from_a_wrapped_github_readme(self):
        evidence = {"kind": "public repository", "url": "https://github.com/fixture/compiler"}
        readme = "A Rust compiler pass.\n" + "Long README content.\n" * 250
        encoded = base64.encodebytes(readme.encode()).decode()
        with patch.object(pilot, "_github", return_value={"encoding": "base64", "content": encoded}):
            assert pilot._model_excerpt(evidence) == readme[:1700]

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

    def test_evidence_budget_and_missing_answers(self):
        rule = {"id": "eligible", "label": "Work authorisation", "allowed": ["yes"]}
        assert pilot.eligibility({}, [rule])[0]["status"] == "unknown"
        assert pilot.eligibility({"eligible": "no"}, [rule])[0]["status"] == "review"
        assert pilot.eligibility({"eligible": " YES "}, [rule])[0]["status"] == "meets"
        assert pilot.model_budget(500, 500) == 25
        assert pilot.model_budget(500, 40) == 4
        assert pilot.model_budget(3000, 300) == 30

    def test_model_findings_require_a_quote_from_the_cited_artifact(self):
        claims = ["Compiler development", "Cross-platform builds", "Vectorization"]
        repo = "https://github.com/fixture/compiler"
        pr = repo + "/pull/53"
        evidence = [
            {"kind": "public GitHub account", "url": "https://github.com/fixture"},
            {"kind": "public repository", "url": repo},
            {"kind": "public pull request", "url": pr},
        ]
        findings = [
            {"criterion": 0, "evidence": 0, "support": "supported", "quote": "A Rust compiler pass"},
            {"criterion": 0, "evidence": 0, "support": "partial", "quote": "A Rust compiler pass"},
            {"criterion": 1, "evidence": 0, "support": "supported", "quote": "Builds on Windows and Linux"},
            {"criterion": 1, "evidence": 2, "support": "supported", "quote": "Builds on Windows and Linux"},
            {"criterion": 2, "evidence": 1, "support": "supported", "quote": "Contains SIMD vectorization"},
        ]
        response = {"choices": [{"message": {"content": json.dumps({"findings": findings})}}]}
        settings = {"EMPLOYER_MODEL_URL": "http://127.0.0.1:11516/v1/chat/completions",
                    "EMPLOYER_MODEL_NAME": "test-model"}
        with (patch.dict(os.environ, settings),
              patch.object(pilot, "_model_excerpt", side_effect=["A Rust\ncompiler pass", "Builds on Windows and Linux"]),
              patch.object(pilot, "_provider_json", return_value=response) as request):
            assert pilot._model(claims, evidence) == [
                {"criterion": claims[0], "url": repo, "support": "supported", "quote": "A Rust compiler pass"}
            ]
            sent = json.loads(request.call_args.kwargs["json"]["messages"][1]["content"])
            assert [item["evidence"] for item in sent["evidence"]] == [0, 1]
        with (patch.dict(os.environ, settings), patch.object(pilot, "_model_excerpt", return_value=""),
              patch.object(pilot, "_provider_json") as request):
            assert pilot._model(claims, evidence) == []
            request.assert_not_called()

    def test_openrouter_pilot_routes_only_to_free_providers_with_json_support(self):
        settings = {"EMPLOYER_MODEL_URL": "https://openrouter.ai/api/v1/chat/completions",
                    "EMPLOYER_MODEL_NAME": "openrouter/free"}
        response = {"choices": [{"message": {"content": '{"findings":[]}'}}]}
        with (patch.dict(os.environ, settings),
              patch.object(pilot, "_model_excerpt", return_value="Compiler evidence"),
              patch.object(pilot, "_provider_json", return_value=response) as request):
            pilot._model(["Compiler"], [{"kind": "public repository", "url": "https://github.com/fixture/compiler"}])
            assert request.call_args.kwargs["json"]["provider"] == {
                "data_collection": "deny", "require_parameters": True,
                "max_price": {"prompt": 0, "completion": 0, "request": 0},
            }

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
        self.enterContext(patch.object(dashboard, "job_liveness_gate", lambda conn, job_id: {"state": "active"}))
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
        assert handler.send_json.call_args.args[0]["applications"] == []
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
        apps = pilot.list_applications(conn, org_id, ashby_job)
        assert {app["application_id"] for app in apps if app["referral_verified"]} == {application}
        assert pilot.list_applications(conn, org_id + 1, ashby_job) == []

        feedback = {"application_id": application, "verdict": "mixed", "minutes": 12}
        with self.assertRaisesRegex(ValueError, "No review access"):
            pilot.save_review(conn, {**seat, "org_id": org_id + 1}, feedback)
        pilot.save_review(conn, seat, feedback)
        pilot.save_review(conn, seat, {**feedback, "verdict": "supported", "minutes": 8})
        reviewed = next(app for app in pilot.list_applications(conn, org_id, ashby_job, seat["member_id"])
                        if app["application_id"] == application)
        assert (reviewed["review_verdict"], reviewed["review_minutes"]) == ("supported", 8)
        assert all(app["review_verdict"] is None for app in apps)
        metrics = pilot.review_metrics(conn, org_id, ashby_job)
        assert (metrics["reviews"], metrics["reviewed"], metrics["median_minutes"]) == (1, 1, 8)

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
