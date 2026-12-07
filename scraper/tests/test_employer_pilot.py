"""Referral and workspace regressions for the Ashby pilot."""

import os
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))

import employer_pilot as pilot
import organizations as orgs


def test_evidence_budget_and_missing_answers():
    rule = {"id": "eligible", "label": "Work authorisation", "allowed": ["yes"]}
    assert pilot.eligibility({}, [rule])[0]["status"] == "unknown"
    assert pilot.eligibility({"eligible": "no"}, [rule])[0]["status"] == "review"
    assert pilot.eligibility({"eligible": " YES "}, [rule])[0]["status"] == "meets"
    assert pilot.model_budget(500, 500) == 25
    assert pilot.model_budget(500, 40) == 4
    assert pilot.model_budget(3000, 300) == 30


@pytest.fixture
def pilot_db():
    dsn = os.environ.get("EMPLOYER_PILOT_TEST_DSN")
    if not dsn:
        pytest.skip("Set EMPLOYER_PILOT_TEST_DSN to run the PostgreSQL pilot regression")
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
            cur.execute("CREATE TABLE jobs (id BIGINT PRIMARY KEY, url TEXT NOT NULL)")
        conn.commit()
        yield conn
    finally:
        conn.rollback()
        with conn.cursor() as cur:
            cur.execute(sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(sql.Identifier(schema)))
        conn.commit()
        conn.close()


def test_org_grants_and_confirmed_referral_lifecycle(pilot_db, monkeypatch):
    conn = pilot_db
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
    orgs.add_seat(conn, org, email, "org_admin", invited_by="ops", workspaces=["employers", "quant"])
    orgs.add_seat(conn, other, email, "analyst", invited_by="ops", workspaces=["edu"])
    seats = orgs.memberships_for(conn, "user_registered", email)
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

    monkeypatch.setattr(pilot, "_ashby", fake_ashby)
    link = {"job_id": 1, "url": url + "?utm_source=pilot", "ashby_job_id": ashby_job,
            "source_id": source, "fee_minor": 90000, "currency": "USD", "terms_ref": "pilot-eg",
            "positive_app": positive, "negative_app": negative}
    pilot.save_link(conn, org, "ops", link)
    with conn.cursor() as cur:
        cur.execute("UPDATE employer_apply_links SET verified_at=NOW()-INTERVAL '25 minutes'")
    conn.commit()
    records[application]["createdAt"] = (now - timedelta(minutes=20)).isoformat()
    pilot.sync_role(conn, seat, ashby_job)
    apps = pilot.list_applications(conn, org_id, ashby_job)
    assert {app["application_id"] for app in apps if app["referral_verified"]} == {application}
    assert pilot.list_applications(conn, org_id + 1, ashby_job) == []

    start = {"application_id": application, "actual_start": date.today().isoformat(), "attested": True}
    with pytest.raises(ValueError, match="does not show"):
        pilot.confirm_start(conn, seat, email, start)
    assert pilot.settlement(conn, org) == []
    records[application]["status"] = "Hired"
    with pytest.raises(ValueError, match="Attest"):
        pilot.confirm_start(conn, seat, email, {**start, "attested": False})
    pilot.confirm_start(conn, seat, email, start)
    pilot.confirm_start(conn, seat, email, start)
    assert [row["state"] for row in pilot.settlement(conn, org)] == ["payable"]
    assert not pilot.settlement(conn, other)
    with pytest.raises(ValueError, match="invoice"):
        pilot.settlement(conn, org, {"application_id": application, "state": "settled"})
    paid = pilot.settlement(conn, org, {"application_id": application, "state": "settled", "invoice_ref": "INV-1"})
    assert [(row["state"], row["fee_minor"], row["invoice_ref"]) for row in paid] == [("settled", 90000, "INV-1")]
