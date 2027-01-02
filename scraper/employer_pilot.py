"""Reading an employer's ATS, the tables behind the applicant queue, and referral settlement.

The queue, decisions and access log people work with are in employer_queue.py."""

import hashlib
import json
import os
import re
import logging
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timezone
from urllib.parse import parse_qs, parse_qsl, quote, urlencode, urlsplit
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import httpx


SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS employer_roles (
    org_id INTEGER NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    ashby_job_id TEXT NOT NULL,
    title TEXT NOT NULL,
    post_id BIGINT,
    policy JSONB NOT NULL,
    active BOOLEAN NOT NULL DEFAULT TRUE,
    last_sync TIMESTAMPTZ,
    PRIMARY KEY (org_id, ashby_job_id)
);
ALTER TABLE employer_roles ADD COLUMN IF NOT EXISTS sync_state TEXT;
ALTER TABLE employer_roles ADD COLUMN IF NOT EXISTS sync_token TEXT;
ALTER TABLE employer_roles ADD COLUMN IF NOT EXISTS sync_started TIMESTAMPTZ;
CREATE TABLE IF NOT EXISTS employer_applications (
    org_id INTEGER NOT NULL,
    ashby_job_id TEXT NOT NULL,
    application_id TEXT NOT NULL,
    ats_status TEXT NOT NULL,
    ats_source_id TEXT,
    submitted_at TIMESTAMPTZ,
    referral_verified BOOLEAN NOT NULL DEFAULT FALSE,
    findings JSONB NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (org_id, application_id),
    FOREIGN KEY (org_id, ashby_job_id) REFERENCES employer_roles(org_id, ashby_job_id)
);
-- Employer duties are separate from the seat used by Hiring Intel. No scope row = original seat.
CREATE TABLE IF NOT EXISTS employer_scopes (
    member_id INTEGER PRIMARY KEY REFERENCES organization_members(id) ON DELETE CASCADE,
    scope TEXT NOT NULL CHECK (scope IN ('assigned','talent_lead','compliance'))
);
CREATE TABLE IF NOT EXISTS employer_role_members (
    org_id INTEGER NOT NULL,
    ashby_job_id TEXT NOT NULL,
    member_id INTEGER NOT NULL REFERENCES employer_scopes(member_id) ON DELETE CASCADE,
    duty TEXT NOT NULL CHECK (duty IN ('recruiter','hiring_manager','interviewer')),
    PRIMARY KEY (member_id,org_id,ashby_job_id),
    FOREIGN KEY (org_id,ashby_job_id) REFERENCES employer_roles(org_id,ashby_job_id) ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS employer_interviews (
    org_id INTEGER NOT NULL,
    application_id TEXT NOT NULL,
    actor_member_id INTEGER NOT NULL,
    actor_label TEXT NOT NULL,
    note TEXT NOT NULL,
    at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (org_id,application_id,actor_member_id),
    FOREIGN KEY (org_id,application_id) REFERENCES employer_applications(org_id,application_id) ON DELETE CASCADE
);
ALTER TABLE employer_roles ADD COLUMN IF NOT EXISTS closed_at TIMESTAMPTZ;
-- Where the ATS's incremental read left off (ats_token) and when everyone was last read (full_sync_at).
ALTER TABLE employer_roles ADD COLUMN IF NOT EXISTS ats_token TEXT;
ALTER TABLE employer_roles ADD COLUMN IF NOT EXISTS full_sync_at TIMESTAMPTZ;
ALTER TABLE employer_applications ADD COLUMN IF NOT EXISTS ats_stage TEXT;
ALTER TABLE employer_applications ADD COLUMN IF NOT EXISTS missing_syncs INTEGER NOT NULL DEFAULT 0;
UPDATE employer_roles SET closed_at=NOW() WHERE NOT active AND closed_at IS NULL;
-- What people decided and who opened what. Insert only: a change of mind is a new row, and a trigger
-- refuses UPDATE, DELETE and TRUNCATE outside employer_purge(). No foreign key to
-- organization_members on purpose: the record must outlive the seat, so it carries a label.
CREATE TABLE IF NOT EXISTS employer_decisions (
    id BIGSERIAL PRIMARY KEY,
    org_id INTEGER NOT NULL,
    ashby_job_id TEXT NOT NULL,
    application_id TEXT NOT NULL,
    actor_member_id INTEGER,
    actor_label TEXT NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN ('meet','hold','decline','assign','note','undo','ask','assessment')),
    reason TEXT,
    note TEXT,
    assignee_member_id INTEGER,
    assignee_label TEXT,
    evidence_sha256 TEXT,              -- what the applicant had shared when this was decided
    undoes BIGINT,
    at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp()
);
CREATE INDEX IF NOT EXISTS employer_decisions_app ON employer_decisions(org_id, application_id, id);
CREATE UNIQUE INDEX IF NOT EXISTS employer_decisions_undo ON employer_decisions(undoes) WHERE undoes IS NOT NULL;
CREATE TABLE IF NOT EXISTS employer_access_log (
    id BIGSERIAL PRIMARY KEY,
    org_id INTEGER NOT NULL,
    application_id TEXT NOT NULL,
    actor_member_id INTEGER,
    actor_label TEXT NOT NULL,
    what TEXT NOT NULL CHECK (what IN ('open','export')),
    at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp()
);
CREATE INDEX IF NOT EXISTS employer_access_app ON employer_access_log(org_id, application_id, at);
-- Evidence asked of an applicant (evidence_share.py). draft is the applicant's own; snapshot is the frozen
-- copy an employer may see, and exists only while the status is 'shared'.
CREATE TABLE IF NOT EXISTS evidence_requests (
    id UUID PRIMARY KEY,
    org_id INTEGER NOT NULL,
    ashby_job_id TEXT NOT NULL,
    application_id TEXT NOT NULL,
    token_hash TEXT UNIQUE NOT NULL,
    session_hash TEXT,
    clerk_id TEXT,
    status TEXT NOT NULL DEFAULT 'asked'
        CHECK (status IN ('asked','opened','preparing','shared','declined','withdrawn')),
    draft JSONB NOT NULL DEFAULT '[]',
    snapshot JSONB,
    snapshot_sha256 TEXT,
    notice_version TEXT,
    notice_at TIMESTAMPTZ,
    requested_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    expires_at TIMESTAMPTZ NOT NULL,
    shared_at TIMESTAMPTZ,
    withdrawn_at TIMESTAMPTZ,
    UNIQUE (org_id, application_id),
    CHECK (snapshot IS NULL OR status = 'shared')
);
ALTER TABLE evidence_requests ADD COLUMN IF NOT EXISTS practice JSONB;
CREATE INDEX IF NOT EXISTS evidence_requests_person ON evidence_requests(clerk_id) WHERE clerk_id IS NOT NULL;
-- How many people were removed and why; no identifiers.
CREATE TABLE IF NOT EXISTS employer_removals (
    id BIGSERIAL PRIMARY KEY,
    org_id INTEGER NOT NULL,
    ashby_job_id TEXT NOT NULL,
    reason TEXT NOT NULL,
    applicants INTEGER NOT NULL,
    at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE OR REPLACE FUNCTION employer_log_guard() RETURNS trigger LANGUAGE plpgsql AS $fn$
BEGIN
    IF TG_OP = 'DELETE' AND current_setting('employer.purge', TRUE) = 'on' THEN
        RETURN OLD;
    END IF;
    RAISE EXCEPTION 'employer records are append-only';
END $fn$;
DROP TRIGGER IF EXISTS employer_decisions_guard ON employer_decisions;
CREATE TRIGGER employer_decisions_guard BEFORE UPDATE OR DELETE ON employer_decisions
    FOR EACH ROW EXECUTE FUNCTION employer_log_guard();
DROP TRIGGER IF EXISTS employer_decisions_truncate ON employer_decisions;
CREATE TRIGGER employer_decisions_truncate BEFORE TRUNCATE ON employer_decisions
    FOR EACH STATEMENT EXECUTE FUNCTION employer_log_guard();
DROP TRIGGER IF EXISTS employer_access_guard ON employer_access_log;
CREATE TRIGGER employer_access_guard BEFORE UPDATE OR DELETE ON employer_access_log
    FOR EACH ROW EXECUTE FUNCTION employer_log_guard();
DROP TRIGGER IF EXISTS employer_access_truncate ON employer_access_log;
CREATE TRIGGER employer_access_truncate BEFORE TRUNCATE ON employer_access_log
    FOR EACH STATEMENT EXECUTE FUNCTION employer_log_guard();
CREATE OR REPLACE FUNCTION employer_purge(p_org INTEGER, p_apps TEXT[]) RETURNS INTEGER LANGUAGE plpgsql AS $fn$
DECLARE removed INTEGER;
BEGIN
    PERFORM set_config('employer.purge', 'on', TRUE);
    DELETE FROM employer_decisions WHERE org_id = p_org AND application_id = ANY(p_apps);
    DELETE FROM employer_access_log WHERE org_id = p_org AND application_id = ANY(p_apps);
    DELETE FROM evidence_requests WHERE org_id = p_org AND application_id = ANY(p_apps);
    DELETE FROM employer_applications WHERE org_id = p_org AND application_id = ANY(p_apps);
    GET DIAGNOSTICS removed = ROW_COUNT;
    PERFORM set_config('employer.purge', 'off', TRUE);
    RETURN removed;
END $fn$;
-- Assessments made before the log existed. The self-typed minutes are not carried over.
DO $mig$
BEGIN
    IF to_regclass('employer_application_reviews') IS NOT NULL THEN
        INSERT INTO employer_decisions
            (org_id, ashby_job_id, application_id, actor_member_id, actor_label, kind, reason, at)
        SELECT f.org_id, a.ashby_job_id, f.application_id, f.member_id, m.email, 'assessment', f.verdict, f.reviewed_at
          FROM employer_application_reviews f
          JOIN employer_applications a ON a.org_id = f.org_id AND a.application_id = f.application_id
          JOIN organization_members m ON m.id = f.member_id;
        DROP TABLE employer_application_reviews;
    END IF;
END $mig$;
CREATE TABLE IF NOT EXISTS employer_apply_links (
    job_id BIGINT PRIMARY KEY,
    org_id INTEGER NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    url TEXT NOT NULL,
    ashby_job_id TEXT,
    source_id TEXT,
    verified_at TIMESTAMPTZ,
    verified_by TEXT,
    fee_minor INTEGER CHECK (fee_minor > 0),
    currency TEXT,
    terms_ref TEXT,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
ALTER TABLE employer_apply_links ADD COLUMN IF NOT EXISTS terms_ref TEXT;
ALTER TABLE employer_apply_links ADD COLUMN IF NOT EXISTS redirect_active BOOLEAN NOT NULL DEFAULT TRUE;
ALTER TABLE employer_apply_links ADD COLUMN IF NOT EXISTS stopped_at TIMESTAMPTZ;
ALTER TABLE employer_apply_links ADD COLUMN IF NOT EXISTS ashby_posting_id TEXT;
CREATE UNIQUE INDEX IF NOT EXISTS employer_verified_source_unique
    ON employer_apply_links(org_id,ashby_job_id,source_id) WHERE verified_at IS NOT NULL;
CREATE TABLE IF NOT EXISTS employer_frappe_clicks (
    digest TEXT PRIMARY KEY,
    job_id BIGINT NOT NULL REFERENCES employer_apply_links(job_id) ON DELETE CASCADE,
    event_id BIGINT UNIQUE,
    clicked_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
    application_id TEXT,
    UNIQUE(job_id, application_id)
);
CREATE INDEX IF NOT EXISTS employer_click_expiry ON employer_frappe_clicks(clicked_at)
    WHERE application_id IS NULL;
CREATE TABLE IF NOT EXISTS employer_target_apply_links (
    target_id TEXT PRIMARY KEY,
    org_id INTEGER NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    parameters JSONB NOT NULL
);
CREATE TABLE IF NOT EXISTS employer_start_commissions (
    org_id INTEGER NOT NULL,
    application_id TEXT NOT NULL,
    candidate_id TEXT,
    terms_ref TEXT,
    actual_start DATE NOT NULL,
    confirmed_by TEXT NOT NULL,
    confirmed_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    fee_minor INTEGER NOT NULL CHECK (fee_minor > 0),
    currency TEXT NOT NULL,
    state TEXT NOT NULL DEFAULT 'payable' CHECK (state IN ('payable','disputed','settled')),
    invoice_ref TEXT,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (org_id, application_id)
);
-- A commission is a billing record: it stays when the application it came from is removed.
ALTER TABLE employer_start_commissions
    DROP CONSTRAINT IF EXISTS employer_start_commissions_org_id_application_id_fkey;
ALTER TABLE employer_start_commissions DROP CONSTRAINT IF EXISTS employer_start_commissions_org_id_fkey;
ALTER TABLE employer_start_commissions ADD COLUMN IF NOT EXISTS candidate_id TEXT;
ALTER TABLE employer_start_commissions ADD COLUMN IF NOT EXISTS terms_ref TEXT;
CREATE UNIQUE INDEX IF NOT EXISTS employer_commission_candidate_unique
    ON employer_start_commissions(org_id, candidate_id) WHERE candidate_id IS NOT NULL;
-- Work fetched before anyone agreed to it, and the model verdicts drawn from it, are cleared.
-- Dropping ats_updated_at makes the next sync read the form again. A second run matches no row.
UPDATE employer_applications
   SET findings = findings - 'evidence' - 'model' - 'model_attempted' - 'criteria' - 'ats_updated_at'
 WHERE jsonb_exists_any(findings, ARRAY['evidence','model','model_attempted','criteria']);
UPDATE employer_roles SET policy = policy - 'model_enabled' WHERE jsonb_exists(policy, 'model_enabled');
"""


class ProviderError(Exception):
    pass


class FieldError(ValueError):
    """A mistake in one field of the role form, so the page can put the message beside it."""

    def __init__(self, field, message):
        super().__init__(message)
        self.field = field


def _uuid(value):
    try:
        return str(UUID(str(value)))
    except (ValueError, TypeError, AttributeError) as exc:
        raise ValueError("Enter a valid Ashby ID.") from exc


def _role_id(value):
    if isinstance(value, str) and value.startswith("frappe:"):
        key = value.removeprefix("frappe:")
        if key.strip() == key and 0 < len(key) <= 140 and all(c.isprintable() for c in key):
            return value
        raise ValueError("Enter a valid Frappe Job Opening ID.")
    return _uuid(value)


def _application_id(value):
    if isinstance(value, str) and value.startswith("frappe:"):
        if re.fullmatch(r"frappe:HR-APP-[0-9]{4}-[0-9]{1,20}", value):
            return value
        raise ValueError("Use a standard Frappe Job Applicant ID (HR-APP-...).")
    return _uuid(value)


def _frappe_connection(org_key, *, for_careers=False):
    try:
        config = json.loads(os.environ.get("EMPLOYER_FRAPPE_CONNECTIONS") or "{}")
        entry = config.get(org_key)
        origin = urlsplit((entry.get("careers_origin") or entry["origin"]) if for_careers else entry["origin"])
        token = entry["token"]
        zone = ZoneInfo(entry["timezone"])
    except (AttributeError, KeyError, TypeError, ValueError, ZoneInfoNotFoundError) as exc:
        raise ValueError("Ask Ops to configure this organisation's Frappe HR connection.") from exc
    channel = os.environ.get("APP_CHANNEL")
    local = (origin.hostname in {"localhost", "127.0.0.1"} and channel not in {"beta", "production"})
    beta_tunnel = (channel == "beta" and origin.hostname == "127.0.0.1"
                   and os.environ.get("EMPLOYER_FRAPPE_BETA_LOOPBACK") == "1")
    if (not origin.hostname or origin.username or origin.password
            or origin.scheme not in (("http", "https") if local or beta_tunnel else ("https",))
            or origin.path not in ("", "/") or origin.query or origin.fragment
            or not isinstance(token, str) or not re.fullmatch(r"[A-Za-z0-9]+:[A-Za-z0-9]+", token)):
        raise ValueError("The Frappe HR connection configuration is invalid.")
    return origin._replace(path="").geturl(), token, zone


def _frappe_read(connection, kind, name=None, **params):
    origin, token, _ = connection
    path = quote(kind, safe="")
    if name is not None:
        path += "/" + quote(name, safe="")
    result = _provider_json(origin + "/api/resource/" + path, method="GET",
                            headers={"Authorization": "token " + token},
                            params={key: json.dumps(value) if isinstance(value, list) else value
                                    for key, value in params.items()})
    expected = dict if name is not None else list
    if not isinstance(result, dict) or not isinstance(result.get("data"), expected):
        raise ProviderError("Frappe HR returned an invalid document response.")
    return result["data"]


_FRAPPE_FIELDS = ["name", "job_title", "source", "status", "creation", "modified", "resume_link"]


CLICK_FIELD = "custom_employed_click"


def frappe_destination(cur, job_id, dest, event_id):
    """Only exact, verified Frappe routes can receive a browser receipt."""
    parsed = urlsplit(dest)
    if CLICK_FIELD in parse_qs(parsed.query, keep_blank_values=True):
        return dest
    token = uuid4().hex
    cur.execute("""INSERT INTO employer_frappe_clicks (digest, job_id, event_id)
                   SELECT %s,job_id,%s FROM employer_apply_links
                   WHERE job_id=%s AND url=%s AND redirect_active AND verified_at IS NOT NULL
                     AND ashby_job_id LIKE 'frappe:%%' AND stopped_at IS NULL
                   RETURNING job_id""",
                (hashlib.sha256(token.encode()).hexdigest(), event_id, job_id, dest))
    if not cur.fetchone():
        return dest
    return parsed._replace(query=parsed.query + "&" + CLICK_FIELD + "=" + token).geturl()


def _click_matches(cur, org_id, record, submitted, *, bind=False):
    """A receipt binds once, even across sync retries. Never reassign after deletion."""
    token = record.get("employedClick")
    if not submitted or not isinstance(token, str) or not re.fullmatch("[a-f0-9]{32}", token):
        return False
    digest = hashlib.sha256(token.encode()).hexdigest()
    cur.execute("""SELECT c.application_id, c.job_id FROM employer_frappe_clicks c
                   JOIN employer_apply_links l ON l.job_id=c.job_id
                   WHERE c.digest=%s AND l.org_id=%s AND l.ashby_job_id=%s AND l.source_id=%s
                     AND l.ashby_posting_id=%s AND l.verified_at<=c.clicked_at
                     AND (l.stopped_at IS NULL OR %s<l.stopped_at)
                     AND %s BETWEEN c.clicked_at AND c.clicked_at + INTERVAL '7 days'
                   FOR UPDATE OF c""",
                (digest, org_id, _job(record), _source(record), record.get("appliedViaJobPostingId"),
                 submitted, submitted))
    row = cur.fetchone()
    if not row:
        return False
    if row[0] is not None or not bind:
        return row[0] == record["id"]
    cur.execute("""UPDATE employer_frappe_clicks SET application_id=%s WHERE digest=%s
                   AND NOT EXISTS (SELECT 1 FROM employer_frappe_clicks
                                   WHERE job_id=%s AND application_id=%s)""",
                (record["id"], digest, row[1], record["id"]))
    return bool(cur.rowcount)


def _frappe_fields(policy):
    custom = {key for key in [policy["evidence_field"], *(rule["id"] for rule in policy["rules"])]
              if re.fullmatch(r"custom_[a-z0-9_]+", key)}
    return [*_FRAPPE_FIELDS, *sorted(custom - {CLICK_FIELD})]


def _frappe_record(row, zone, policy):
    role = "frappe:" + str(row.get("job_title") or "")
    answers = {key: row[key] for key in _frappe_fields(policy) if key in row
               and (key == "resume_link" or key.startswith("custom_"))}
    try:
        created = datetime.fromisoformat(row.get("creation") or "")
        if created.tzinfo is None:
            created = created.replace(tzinfo=zone)
        submitted = created.astimezone(timezone.utc).isoformat()
    except (TypeError, ValueError):
        submitted = None
    return {"id": _application_id("frappe:" + str(row.get("name") or "")), "jobId": role,
            "employedClick": row.get(CLICK_FIELD),
            "appliedViaJobPostingId": role, "source": {"id": row.get("source") or None},
            "status": row.get("status"), "createdAt": submitted, "updatedAt": row.get("modified"),
            "applicationFormSubmissions": [{"submittedValues": answers}]}


def _frappe_batch(org_key, job_id, policy):
    connection = _frappe_connection(org_key)
    opening = job_id.removeprefix("frappe:")
    records = {}
    for offset in range(0, 501, 100):
        limit = min(100, 501 - offset)
        rows = _frappe_read(connection, "Job Applicant", filters=[["job_title", "=", opening]],
                            fields=_frappe_fields(policy) + ([CLICK_FIELD] if policy.get("read_click") else []),
                            order_by="creation desc, name desc",
                            limit_start=offset, limit_page_length=limit)
        for row in rows:
            if not isinstance(row, dict) or row.get("job_title") != opening:
                raise ProviderError("Frappe HR returned an application outside the requested opening.")
            record = _frappe_record(row, connection[2], policy)
            records[record["id"]] = record
        if len(rows) < limit:
            break
    return list(records.values())[:500], len(records) > 500


def _application_info(org_key, app, *, expand=False, policy=None, read_click=False):
    if not app.startswith("frappe:"):
        return _ashby(org_key, "application.info", {
            "applicationId": app, **({"expand": ["applicationFormSubmissions"]} if expand else {})
        })["results"]
    connection = _frappe_connection(org_key)
    # The list endpoint supports a field allowlist; avoid returning contact or attachment data.
    rows = _frappe_read(connection, "Job Applicant", filters=[["name", "=", app.removeprefix("frappe:")]],
                        fields=(_frappe_fields(policy) if policy else _FRAPPE_FIELDS) +
                               ([CLICK_FIELD] if read_click else []), limit_page_length=2)
    if len(rows) != 1 or not isinstance(rows[0], dict):
        raise ProviderError("The Frappe HR application is unavailable.")
    record = _frappe_record(rows[0], connection[2], policy or {"rules": [], "evidence_field": ""})
    if record["id"] != app:
        raise ProviderError("Frappe HR returned a different application.")
    return record


def _frappe_started_employee(org_key, app_id, role_id, start):
    connection = _frappe_connection(org_key)
    opening = _frappe_read(connection, "Job Opening", role_id.removeprefix("frappe:"))
    company = opening.get("company")
    if not company:
        raise ProviderError("The Frappe Job Opening has no company.")
    rows = _frappe_read(connection, "Employee",
                        filters=[["job_applicant", "=", app_id.removeprefix("frappe:")],
                                 ["company", "=", company], ["date_of_joining", "=", start.isoformat()]],
                        fields=["name", "job_applicant", "company", "date_of_joining"], limit_page_length=2)
    if (len(rows) != 1 or not isinstance(rows[0], dict)
            or rows[0].get("job_applicant") != app_id.removeprefix("frappe:")
            or rows[0].get("company") != company or rows[0].get("date_of_joining") != start.isoformat()
            or not rows[0].get("name")):
        raise ValueError("Frappe HR must show one linked employee with the attested joining date.")
    return "frappe:" + hashlib.sha256(str(rows[0]["name"]).encode()).hexdigest()


def _rows(cur):
    keys = [column[0] for column in cur.description]
    return [dict(zip(keys, row)) for row in cur.fetchall()]


def _provider_json(url, *, read_timeout=12, **options):
    try:
        method = options.pop("method")
        with httpx.stream(method, url, timeout=httpx.Timeout(read_timeout, connect=4),
                          follow_redirects=False, **options) as response:
            if response.status_code != 200:
                raise ProviderError("Provider request failed. Check permissions or try again.")
            data = bytearray()
            for chunk in response.iter_bytes(32768):
                data.extend(chunk)
                if len(data) > 2_000_000:
                    raise ProviderError("Provider response exceeded the pilot limit.")
            return json.loads(data)
    except (httpx.HTTPError, ValueError) as exc:
        raise ProviderError("Could not read a provider response.") from exc


def _ashby(org_key, endpoint, body):
    try:
        keys = json.loads(os.environ.get("EMPLOYER_ASHBY_KEYS") or "{}")
    except ValueError as exc:
        raise ProviderError("The Ashby connection configuration is invalid.") from exc
    key = keys.get(org_key) if isinstance(keys, dict) else None
    if not isinstance(key, str) or not key.strip():
        raise ValueError("Ask Ops to configure this organisation's Ashby connection.")
    response = _provider_json("https://api.ashbyhq.com/" + endpoint, method="POST",
                              auth=(key, ""), json=body)
    if not isinstance(response, dict) or response.get("success") is not True:
        raise ProviderError("Ashby did not accept the request.")
    return response


# What the ATS says about a person, held in this process only. Names and answers are never written to
# the database; the queue and the drawer read them live and keep them here for a quarter of an hour.
LIVE_SECONDS = 900
_LIVE: dict = {}
_LIVE_LOCK = threading.Lock()


def hold_live(org_key, app_id, **fields):
    now = time.monotonic()
    with _LIVE_LOCK:
        if len(_LIVE) > 5000:
            for key in [k for k, (until, _) in _LIVE.items() if until < now] or list(_LIVE)[:1000]:
                del _LIVE[key]
        until, held = _LIVE.get((org_key, app_id), (0, {}))
        _LIVE[(org_key, app_id)] = (now + LIVE_SECONDS, {**(held if until >= now else {}), **fields})


def held_live(org_key, app_id):
    with _LIVE_LOCK:
        until, held = _LIVE.get((org_key, app_id), (0, {}))
        return dict(held) if until >= time.monotonic() else {}


def _submitted(record):
    value = record.get("createdAt")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (ValueError, AttributeError):
        return None
    return parsed if parsed.tzinfo else None


def _source(record):
    return (record.get("source") or {}).get("id")


def _job(record):
    return record.get("jobId") or (record.get("job") or {}).get("id")


def _answers(record):
    answers = {}
    for form in record.get("applicationFormSubmissions") or []:
        if not isinstance(form, dict):
            continue
        submitted = form.get("submittedValues")
        if isinstance(submitted, dict):
            answers.update(submitted)
        fields = submitted if isinstance(submitted, list) else form.get("fieldSubmissions") or []
        for item in fields:
            if isinstance(item, dict) and item.get("fieldId") and "value" in item:
                answers[str(item["fieldId"])] = item["value"]
    return answers


def _answer_values(answer):
    """A form answer as the list of values it holds: one for a text or single choice, several for a
    multi-select, none when it is empty."""
    if isinstance(answer, dict):
        answer = answer.get("value")
    values = answer if isinstance(answer, list) else [answer]
    return [str(value).strip() for value in values
            if isinstance(value, (str, bool, int, float)) and str(value).strip()]


def eligibility(answers, rules):
    """met / to check / unanswered for each requirement. A choice matches when any chosen option is an
    accepted one. A free-text question ("show") is never matched: a person reads it."""
    results = []
    for rule in rules:
        values = [value.casefold() for value in _answer_values(answers.get(rule["id"]))]
        if not values:
            status = "unknown"
        elif rule.get("show"):
            status = "read"
        else:
            status = "meets" if set(values) & set(rule["allowed"]) else "review"
        results.append({"criterion": rule["label"], "status": status})
    return results


def answer_words(answer, rule):
    """What the applicant answered, in the words the form showed them."""
    labels = {str(value).casefold(): label for value, label in (rule.get("options") or [])}
    words = [labels.get(value.casefold(), {"true": "Yes", "false": "No"}.get(value.casefold(), value))
             for value in _answer_values(answer)]
    return ", ".join(words)[:600] or None


_GITHUB_LOGIN = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})\Z")
_GITHUB_REPO = re.compile(r"[A-Za-z0-9_.-]{1,100}\Z")


def _github(path):
    headers = {"Accept": "application/vnd.github+json"}
    if token := os.environ.get("EMPLOYER_GITHUB_TOKEN"):
        headers["Authorization"] = "Bearer " + token
    return _provider_json("https://api.github.com/" + path, method="GET", headers=headers)


def _unchecked(url, kind):
    """The provider could not be read. That says nothing about the person, so it is stored as
    "not checked" and never as an absence."""
    return {"url": url, "kind": kind, "status": "unchecked",
            "observed_at": datetime.now(timezone.utc).isoformat()}


def fingerprint(links, owner_ids=()):
    """Facts about GitHub links a person chose to share. Only the consent flow calls this: a sync
    never does. `owner_ids` are the numeric GitHub ids the person proved are theirs. Logins can be
    renamed and reused, so a pull request is theirs only when its author's id is one of these."""
    owned = {int(value) for value in owner_ids}
    evidence = []
    for link in list(dict.fromkeys(links))[:3]:
        try:
            parsed = urlsplit(link)
        except ValueError:
            continue
        if parsed.scheme != "https" or parsed.netloc.lower() != "github.com":
            continue
        parts = parsed.path.strip("/").split("/")
        if not _GITHUB_LOGIN.fullmatch(parts[0]):
            continue
        if len(parts) > 1 and (not _GITHUB_REPO.fullmatch(parts[1]) or parts[1] in (".", "..")):
            continue
        seen = {"status": "read", "observed_at": datetime.now(timezone.utc).isoformat()}
        if len(parts) == 1:
            url, kind = "https://github.com/" + parts[0], "public GitHub account"
            try:
                profile = _github("users/" + parts[0])
                evidence.append({"url": url, "kind": kind, **seen,
                                 "theirs": bool(owned) and profile.get("id") in owned})
            except (ProviderError, AttributeError, TypeError):
                evidence.append(_unchecked(url, kind))
        elif len(parts) == 2:
            base = "/".join(parts)
            url, kind = "https://github.com/" + base, "public repository"
            try:
                repo = _github("repos/" + base)
                languages = _github("repos/" + base + "/languages")
                evidence.append({"url": url, "kind": kind, **seen,
                                 "title": str(repo.get("description") or "")[:200],
                                 "context": "Fork" if repo.get("fork") else "Original repository",
                                 "theirs": bool(owned) and (repo.get("owner") or {}).get("id") in owned,
                                 "languages": dict(sorted(languages.items(), key=lambda pair: pair[1],
                                                          reverse=True)[:5])})
            except (ProviderError, AttributeError, TypeError):
                evidence.append(_unchecked(url, kind))
        elif (len(parts) == 4 and parts[2] == "pull" and parts[3].isascii()
              and parts[3].isdecimal() and len(parts[3]) <= 12):
            base = "/".join(parts[:2])
            url, kind = "https://github.com/" + "/".join(parts), "public pull request"
            try:
                pull = _github("repos/" + base + "/pulls/" + parts[3])
                author = pull.get("user") or {}
                evidence.append({"url": url, "kind": kind, **seen, "merged_at": pull.get("merged_at"),
                                 "author": author.get("login"),
                                 "theirs": bool(owned) and author.get("id") in owned,
                                 "title": str(pull.get("title") or "")[:200]})
            except (ProviderError, AttributeError, TypeError):
                evidence.append(_unchecked(url, kind))
    return evidence


# Ashby and Frappe field types whose answer is the person's own words.
FREE_TEXT = {"String", "LongText", "Email", "Phone", "SocialLink", "Date", "Number", "Score", "File",
             "Data", "Text", "Small Text", "Long Text", "Text Editor", "Int", "Float", "Attach"}
DEFAULT_REASONS = ["A stated requirement is not met", "Experience the role needs is not shown",
                   "Withdrew or cannot take the role", "Role filled or closed"]
RETENTION_DAYS = 90


def _reasons(value):
    """The job-related reasons a person may give for not advancing someone, set per role."""
    if value is None:
        return list(DEFAULT_REASONS)
    reasons = list(dict.fromkeys(" ".join(str(x).split())[:120] for x in value if str(x).strip())) \
        if isinstance(value, list) else []
    if not 1 <= len(reasons) <= 12:
        raise FieldError("reasons", "Give one to twelve job-related reasons.")
    return reasons


def _retention(value):
    if value in (None, ""):
        return RETENTION_DAYS
    if type(value) is not int or not 1 <= value <= 3650:
        raise FieldError("retention_days", "Enter how many days to keep applicants, from 1 to 3650.")
    return value


def _rules(rows):
    if not isinstance(rows, list) or len(rows) > 10:
        raise FieldError("rules", "Use up to ten requirements.")
    normalized = []
    for row in rows:
        if not (isinstance(row, dict) and row.get("id") and str(row.get("label") or "").strip()):
            field = "rule:" + str(row.get("id") or "") if isinstance(row, dict) else "rules"
            raise FieldError(field, "Each requirement needs a question and a name.")
        rule = {"id": str(row["id"])[:128], "label": " ".join(str(row["label"]).split())[:120]}
        if row.get("type"):
            rule["type"] = str(row["type"])[:30]
        if row.get("show") or rule.get("type") in FREE_TEXT:
            rule["show"] = True          # nobody can write down every good answer in advance
        else:
            allowed = row.get("allowed")
            if not isinstance(allowed, list) or not allowed:
                raise FieldError("rule:" + rule["id"], f"Tick at least one accepted answer for “{rule['label']}”.")
            rule["allowed"] = [str(x).strip().casefold()[:120] for x in allowed[:50]]
            if isinstance(row.get("options"), list):
                rule["options"] = [[str(o[0])[:120], str(o[1])[:160]] for o in row["options"][:100]
                                   if isinstance(o, list) and len(o) == 2]
        normalized.append(rule)
    return normalized


def role_policy(body):
    return {"rules": _rules(body.get("rules", [])),
            "evidence_field": str(body.get("evidence_field") or "")[:128],
            "reasons": _reasons(body.get("reasons")), "retention_days": _retention(body.get("retention_days"))}


def save_role(conn, org_id, body):
    try:
        job_id = _role_id(body.get("ashby_job_id"))
    except ValueError as exc:
        raise FieldError("role", "Pick a role from the list.") from exc
    title = str(body.get("title") or "").strip()[:160]
    if not title:
        raise FieldError("role", "Pick a role from the list.")
    policy = role_policy(body)
    with conn.cursor() as cur:
        # New rules apply to everyone, so the next sync reads everyone again (ats_token cleared).
        cur.execute("""INSERT INTO employer_roles (org_id,ashby_job_id,title,policy,active,closed_at)
                       VALUES (%s,%s,%s,%s,%s,NULL) ON CONFLICT (org_id,ashby_job_id)
                       DO UPDATE SET title=EXCLUDED.title,policy=EXCLUDED.policy,active=EXCLUDED.active,
                         ats_token=NULL,
                         closed_at=CASE WHEN EXCLUDED.active THEN NULL
                                        ELSE COALESCE(employer_roles.closed_at,NOW()) END""",
                    (org_id, job_id, title, json.dumps(policy), body.get("active", True) is not False))
    conn.commit()


# --- reading what a role could be set up from, so nobody types an id --------------------------

def connections(org_key):
    """Which ATSs Ops has connected for this organisation."""
    found = []
    try:
        if str((json.loads(os.environ.get("EMPLOYER_ASHBY_KEYS") or "{}") or {}).get(org_key) or "").strip():
            found.append("ashby")
    except (ValueError, AttributeError):
        pass
    try:
        _frappe_connection(org_key)
        found.append("frappe")
    except ValueError:
        pass
    return found


def ats_roles(org_key):
    """Open roles in the connected ATSs."""
    roles = []
    for provider in connections(org_key):
        if provider == "ashby":
            cursor = None
            for _ in range(10):
                reply = _ashby(org_key, "job.list", {"status": ["Open"], "limit": 100,
                                                     **({"cursor": cursor} if cursor else {})})
                roles += [{"id": str(job["id"]), "title": str(job.get("title") or "Untitled role")[:160],
                           "provider": "Ashby"} for job in reply.get("results") or [] if job.get("id")]
                cursor = reply.get("nextCursor")
                if not reply.get("moreDataAvailable") or not cursor:
                    break
        else:
            rows = _frappe_read(_frappe_connection(org_key), "Job Opening", filters=[["status", "=", "Open"]],
                                fields=["name", "job_title"], limit_page_length=200)
            roles += [{"id": "frappe:" + str(row["name"]), "title": str(row.get("job_title") or row["name"])[:160],
                       "provider": "Frappe HR"} for row in rows if isinstance(row, dict) and row.get("name")]
    return sorted(roles, key=lambda role: role["title"].casefold())


_CONTACT = {"_systemfield_name", "_systemfield_email", "_systemfield_phone", "_systemfield_resume"}


def ats_questions(org_key, job_id):
    """The role's application form as questions to pick from. Contact details and files are left out."""
    job_id = _role_id(job_id)
    if job_id.startswith("frappe:"):
        rows = _frappe_read(_frappe_connection(org_key), "Custom Field",
                            filters=[["dt", "=", "Job Applicant"], ["hidden", "=", 0]],
                            fields=["fieldname", "label", "fieldtype", "options"], order_by="idx asc",
                            limit_page_length=100)
        questions = [{"id": "resume_link", "label": "Résumé link", "type": "Data", "options": []}]
        for row in rows:
            name, kind = str(row.get("fieldname") or ""), str(row.get("fieldtype") or "")
            if not re.fullmatch(r"custom_[a-z0-9_]+", name) or kind not in FREE_TEXT | {"Select", "Check"} \
                    or kind == "Attach":
                continue
            options = [["1", "Yes"], ["0", "No"]] if kind == "Check" else [
                [value, value] for value in str(row.get("options") or "").split("\n") if value.strip()] \
                if kind == "Select" else []
            questions.append({"id": name, "label": str(row.get("label") or name)[:120], "type": kind, "options": options})
        return questions
    job = _ashby(org_key, "job.info", {"id": job_id})["results"]
    questions = {}
    for posting in (job.get("jobPostingIds") or [])[:3]:
        info = _ashby(org_key, "jobPosting.info", {"jobPostingId": posting, "includeUnpublishedJobPostings": True})
        form = (info.get("results") or {}).get("applicationFormDefinition") or {}
        entries = [entry for part in [form, *(form.get("sections") or [])] for entry in part.get("fields") or []]
        for entry in entries:
            field = entry.get("field") or {}
            path, kind = str(field.get("path") or ""), str(field.get("type") or "")
            if not path or path in _CONTACT or kind in ("File", "Email", "Phone") or path in questions:
                continue
            options = [["true", "Yes"], ["false", "No"]] if kind == "Boolean" else [
                [str(option.get("value")), str(option.get("label") or option.get("value"))]
                for option in field.get("selectableValues") or []]
            questions[path] = {"id": path, "label": str(field.get("title") or path)[:120],
                               "type": kind if options or kind in FREE_TEXT else "String", "options": options}
    return list(questions.values())


def preview_role(org_key, job_id, body, people=20):
    """What these requirements would say about the most recent applications, read the way a sync reads them."""
    job_id = _role_id(job_id)
    policy = role_policy(body)
    records, _, _ = _application_batch(org_key, job_id, policy)
    recent = sorted(records, key=lambda record: str(record.get("createdAt") or ""), reverse=True)[:people]
    form_policy = {"rules": policy["rules"], "evidence_field": policy["evidence_field"]}
    with ThreadPoolExecutor(max_workers=5) as workers:
        read = list(workers.map(lambda record: _application_inputs(
            org_key, job_id, record, policy, {}, form_policy, False), recent))
    rules = [{"label": rule["label"], "counts": {}} for rule in policy["rules"]]
    for checks, _, _ in read:
        for line, check in zip(rules, checks):
            line["counts"][check["status"]] = line["counts"].get(check["status"], 0) + 1
    return {"people": len(recent), "rules": rules, "with_links": sum(bool(links) for _, links, _ in read)}


def _application_batch(org_key, job_id, policy, token=None):
    """(applications, was it cut off, token for the next incremental read). With a token Ashby returns only
    what changed since; Frappe HR has no such thing and is always read in full."""
    if job_id.startswith("frappe:"):
        return *_frappe_batch(org_key, job_id, policy), None
    records = {}
    cursor = None
    for _ in range(8):
        response = _ashby(org_key, "application.list", {
            "jobId": job_id, "limit": 100,
            **({"cursor": cursor} if cursor else {}), **({"syncToken": token} if token else {}),
        })
        for record in response.get("results", []):
            if _job(record) == job_id and record.get("id"):
                records[record["id"]] = record
                if (record.get("candidate") or {}).get("name"):
                    hold_live(org_key, record["id"], name=str(record["candidate"]["name"])[:120],
                              candidate_id=record["candidate"].get("id"))
        next_cursor = response.get("nextCursor")
        if not response.get("moreDataAvailable"):
            return list(records.values()), False, response.get("syncToken")
        if not next_cursor or next_cursor == cursor:
            raise ProviderError("Ashby returned an invalid pagination cursor.")
        cursor = next_cursor
        if len(records) >= 500:
            break
    return list(records.values())[:500], True, None


_SYNC_SLOTS = threading.BoundedSemaphore(2)
log = logging.getLogger(__name__)


SYNC_MINUTES = 30


def _claim_sync(conn, org_id, job_id):
    token = str(uuid4())
    with conn.cursor() as cur:
        cur.execute("""UPDATE employer_roles
                       SET sync_state='running',sync_token=%s,sync_started=NOW()
                       WHERE org_id=%s AND ashby_job_id=%s AND active
                         AND (sync_state IS DISTINCT FROM 'running'
                              OR sync_started < NOW() - INTERVAL '30 minutes')
                       RETURNING ashby_job_id""", (token, org_id, job_id))
        claimed = cur.fetchone()
    conn.commit()
    return token if claimed else None


def queue_sync(conn, seat, job_id, pool):
    """Sync now, asked for by a person: always a full read."""
    job_id = _role_id(job_id)
    if not _SYNC_SLOTS.acquire(blocking=False):
        raise ValueError("Sync workers are busy. Try again shortly.")
    try:
        token = _claim_sync(conn, seat["org_id"], job_id)
        if not token:
            raise ValueError("Enable the role or wait for its active sync.")
        threading.Thread(target=_run_sync, args=(pool, seat, job_id, token), daemon=True).start()
    except Exception:
        _SYNC_SLOTS.release()
        raise


def _finish_sync(conn, seat, job_id, token, full):
    state = "complete"
    try:
        if sync_role(conn, seat, job_id, full=full)["capped"]:
            state = "capped"
    except Exception as exc:
        conn.rollback()
        state = "failed"
        log.warning("Employer sync failed (%s)", type(exc).__name__)
    with conn.cursor() as cur:
        cur.execute("""UPDATE employer_roles SET sync_state=%s
                       WHERE org_id=%s AND ashby_job_id=%s AND sync_token=%s""",
                    (state, seat["org_id"], job_id, token))
    conn.commit()
    return state


def _run_sync(pool, seat, job_id, token):
    conn = None
    try:
        conn = pool.getconn()
        _finish_sync(conn, seat, job_id, token, True)
    finally:
        try:
            if conn is not None:
                pool.putconn(conn)
        finally:
            _SYNC_SLOTS.release()


def reset_syncs(conn):
    """At start: a sync that was running when the process stopped will never finish, so let go of it."""
    with conn.cursor() as cur:
        cur.execute("UPDATE employer_roles SET sync_state='interrupted' WHERE sync_state='running'")
        reset = cur.rowcount
    conn.commit()
    return reset


def sync_due(conn):
    """Sync, one after another, every open role whose last read started SYNC_MINUTES ago or more."""
    from organizations import trial_state
    with conn.cursor() as cur:
        cur.execute("""SELECT r.org_id,o.org_key,r.ashby_job_id,o.tier,o.created_at,o.trial_ends_at
                       FROM employer_roles r JOIN organizations o ON o.id=r.org_id
                       WHERE r.active AND o.is_active AND NOT o.suspended AND 'employers'=ANY(o.workspaces)
                         AND (r.sync_started IS NULL OR r.sync_started < NOW() - make_interval(mins => %s))
                       ORDER BY r.sync_started NULLS FIRST""", (SYNC_MINUTES,))
        due = cur.fetchall()
    conn.commit()
    done = 0
    for org_id, org_key, job_id, tier, created, ends in due:
        provider = "frappe" if job_id.startswith("frappe:") else "ashby"
        if trial_state(tier, created, ends)["trial_expired"] or provider not in connections(org_key):
            continue
        token = _claim_sync(conn, org_id, job_id)
        if token:
            _finish_sync(conn, {"org_id": org_id, "org_key": org_key}, job_id, token, False)
            done += 1
    return done


def sync_forever(get_pool, *, every=60):
    """Background thread of the dashboard process, which is the one that holds the ATS connections."""
    first = True
    while True:
        pool = get_pool()
        conn = None
        try:
            if pool:
                conn = pool.getconn()
                if first:
                    reset_syncs(conn)
                    first = False
                sync_due(conn)
        except Exception as exc:
            log.warning("Scheduled employer sync skipped (%s)", type(exc).__name__)
        finally:
            if conn is not None:
                try:
                    conn.rollback()
                finally:
                    pool.putconn(conn)
        time.sleep(every)


def _application_inputs(org_key, job_id, record, policy, prior, form_policy, need_posting):
    updated_at = record.get("updatedAt")
    current = updated_at and prior.get("ats_updated_at") == updated_at and prior.get("form_policy") == form_policy
    if current and not need_posting:
        return prior["eligibility"], prior["input_links"], False
    answers = {}
    unavailable = False
    need_form = bool(policy["rules"] or policy["evidence_field"])
    if job_id.startswith("frappe:"):
        answers = _answers(record)
    elif need_form or need_posting:
        try:
            detail = _application_info(org_key, record["id"], expand=need_form)
            if detail.get("id") == record["id"] and _job(detail) == job_id:
                answers = _answers(detail)
                if need_posting:
                    record["appliedViaJobPostingId"] = detail.get("appliedViaJobPostingId")
            else:
                unavailable = True
        except ProviderError:
            unavailable = True
    checks = ([{"criterion": rule["label"], "status": "unreadable"} for rule in policy["rules"]]
              if unavailable else eligibility(answers, policy["rules"]))
    return checks, shared_links(answers.get(policy["evidence_field"])), unavailable


_LINK = re.compile(r"https?://[^\s<>\"'`\\]{4,300}", re.I)


def shared_links(value):
    """The web links an applicant typed, as typed. Nothing here is opened or checked."""
    links = []
    for found in _LINK.findall(str(value or "")[:3000]):
        found = found.rstrip(".,;:!?)]}")
        try:
            host = urlsplit(found).hostname
        except ValueError:
            continue
        if host and "." in host and found not in links:
            links.append(found)
    return links[:5]


def evidence_status(findings, policy):
    """links: the applicant gave some. none: they were asked and gave none. unreadable: the form did
    not load. not_asked: this role has no question for links, so nothing can be said."""
    if findings.get("form_unavailable"):
        return "unreadable"
    if findings.get("input_links"):
        return "links"
    return "none" if policy.get("evidence_field") else "not_asked"


def _attributed(record, submitted, sources):
    source = _source(record)
    return bool(submitted and any(source == sid and submitted >= verified
                                  and (stopped is None or submitted < stopped)
                                  and posting == record.get("appliedViaJobPostingId")
                                  for sid, verified, stopped, posting in sources if posting))


def sync_role(conn, seat, job_id, *, full=True):
    """Read the role's applications, then write them in one short transaction. No transaction is open
    while the ATS is being read, so a slow ATS never holds a lock.

    With full=False only what changed since the last read is fetched, except once a day, after the rules
    changed, or while someone's form is still unreadable. Only a full read can show that a person has gone."""
    job_id = _role_id(job_id)
    org_id, org_key = seat["org_id"], seat["org_key"]
    with conn.cursor() as cur:
        cur.execute("""SELECT policy,ats_token,full_sync_at > NOW() - INTERVAL '24 hours' FROM employer_roles
                       WHERE org_id=%s AND ashby_job_id=%s AND active""", (org_id, job_id))
        role = cur.fetchone()
        if not role:
            raise ValueError("Enable the role before syncing it.")
        cur.execute("""SELECT source_id,verified_at,stopped_at,ashby_posting_id FROM employer_apply_links
                       WHERE org_id=%s AND ashby_job_id=%s AND verified_at IS NOT NULL""", (org_id, job_id))
        sources = cur.fetchall()
        cur.execute("""SELECT application_id,findings FROM employer_applications
                       WHERE org_id=%s AND ashby_job_id=%s""", (org_id, job_id))
        previous = dict(cur.fetchall())
    conn.commit()

    policy, token, recent = role
    read_policy = dict(policy, read_click=True) if sources and job_id.startswith("frappe:") else policy
    if full or not recent or any(found.get("form_unavailable") for found in previous.values()):
        token = None
    try:
        records, capped, next_token = _application_batch(org_key, job_id, read_policy, token)
    except ProviderError:
        if not token:
            raise
        token = None                # an expired token is refused; read everyone instead
        records, capped, next_token = _application_batch(org_key, job_id, read_policy)
    form_policy = {"rules": policy["rules"], "evidence_field": policy["evidence_field"]}

    def read(record):
        need_posting = not record.get("appliedViaJobPostingId") and any(
            _source(record) == source for source, *_ in sources)
        return record, *_application_inputs(org_key, job_id, record, policy, previous.get(record["id"], {}),
                                            form_policy, need_posting)

    with ThreadPoolExecutor(max_workers=5) as workers:
        candidates = list(workers.map(read, records))
    with conn.cursor() as cur:
        cur.execute("""SELECT 1 FROM employer_roles WHERE org_id=%s AND ashby_job_id=%s AND active
                       FOR UPDATE""", (org_id, job_id))
        if not cur.fetchone():
            raise ValueError("The role was closed during the sync.")
        if job_id.startswith("frappe:") and sources:
            cur.execute("""DELETE FROM employer_frappe_clicks WHERE application_id IS NULL
                           AND clicked_at < NOW() - INTERVAL '8 days'
                           AND job_id IN (SELECT job_id FROM employer_apply_links WHERE org_id=%s AND ashby_job_id=%s)""",
                        (org_id, job_id))
            # The oldest submission wins if a browser submitted the same form twice.
            candidates.sort(key=lambda item: (_submitted(item[0]) or datetime.max.replace(tzinfo=timezone.utc),
                                              item[0]["id"]))
        for record, checks, links, unavailable in candidates:
            submitted = _submitted(record)
            referred = _attributed(record, submitted, sources)
            if referred and job_id.startswith("frappe:"):
                referred = _click_matches(cur, org_id, record, submitted, bind=True)
            findings = {"eligibility": checks, "input_links": links, "form_policy": form_policy,
                        "ats_updated_at": None if unavailable else record.get("updatedAt"),
                        "form_unavailable": unavailable}
            cur.execute("""INSERT INTO employer_applications
                       (org_id,ashby_job_id,application_id,ats_status,ats_stage,ats_source_id,submitted_at,
                        referral_verified,findings)
                       VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)
                       ON CONFLICT (org_id,application_id) DO UPDATE SET
                         ashby_job_id=EXCLUDED.ashby_job_id,ats_status=EXCLUDED.ats_status,
                         ats_stage=EXCLUDED.ats_stage,
                         ats_source_id=EXCLUDED.ats_source_id,submitted_at=EXCLUDED.submitted_at,
                         referral_verified=EXCLUDED.referral_verified,findings=EXCLUDED.findings,
                         missing_syncs=0,updated_at=NOW()""",
                        (org_id, job_id, record["id"], str(record.get("status") or "Unknown")[:30],
                         _stage(record), _source(record), submitted, referred,
                         json.dumps(findings)))
        complete = not token and not capped
        removed = _remove_missing(cur, org_id, job_id, [r["id"] for r in records]) if complete else 0
        # The rules may have changed while the ATS was being read: then the token stays cleared.
        cur.execute("""UPDATE employer_roles SET last_sync=NOW(),
                         ats_token=CASE WHEN policy=%s::jsonb THEN %s END,
                         full_sync_at=CASE WHEN %s THEN NOW() ELSE full_sync_at END
                       WHERE org_id=%s AND ashby_job_id=%s""",
                    (json.dumps(policy), next_token, complete, org_id, job_id))
    conn.commit()
    return {"applications": len(records), "removed": removed, "capped": capped}


def _stage(record):
    title = (record.get("currentInterviewStage") or {}).get("title")
    return " ".join(str(title).split())[:80] if title else None


def _remove_missing(cur, org_id, job_id, seen):
    """Someone the ATS no longer lists is removed here after the second complete read without them.
    A failed or capped read never reaches this."""
    cur.execute("""UPDATE employer_applications SET missing_syncs=missing_syncs+1
                   WHERE org_id=%s AND ashby_job_id=%s AND NOT (application_id = ANY(%s))
                   RETURNING application_id,missing_syncs""", (org_id, job_id, seen))
    gone = [app for app, missed in cur.fetchall() if missed >= 2]
    return _remove(cur, org_id, job_id, gone, "removed from the ATS")


def _remove(cur, org_id, job_id, apps, reason):
    if not apps:
        return 0
    cur.execute("SELECT employer_purge(%s,%s)", (org_id, apps))
    removed = cur.fetchone()[0]
    cur.execute("INSERT INTO employer_removals (org_id,ashby_job_id,reason,applicants) VALUES (%s,%s,%s,%s)",
                (org_id, job_id, reason, removed))
    return removed


def purge(cur):
    """Daily retention, called from retention.py: applicants to roles closed longer ago than the role keeps
    them, with the notes, decisions and access log about them. Counts stay in employer_removals."""
    cur.execute("SELECT to_regclass('employer_removals') IS NOT NULL")
    if not cur.fetchone()[0]:
        return 0
    cur.execute("""SELECT a.org_id,a.ashby_job_id,array_agg(a.application_id)
                   FROM employer_applications a JOIN employer_roles r
                     ON r.org_id=a.org_id AND r.ashby_job_id=a.ashby_job_id
                   WHERE NOT r.active AND r.closed_at < NOW() - make_interval(
                         days => COALESCE((r.policy->>'retention_days')::int, %s))
                   GROUP BY a.org_id,a.ashby_job_id""", (RETENTION_DAYS,))
    return sum(_remove(cur, org, job, apps, "retention period ended") for org, job, apps in cur.fetchall())


_TRACKING_KEY = re.compile(r"(?:utm_[a-z_]{1,28}|source|sourceId|gh_src|ref|lever-source)\Z")


def tracking_parameters(query):
    fields = parse_qsl(query.lstrip("?"), keep_blank_values=True, max_num_fields=12)
    params = dict(fields)
    if (len(params) != len(fields) or not fields
            or any(not _TRACKING_KEY.fullmatch(key) or not (0 < len(value) <= 200)
                   or any(ord(c) < 32 or ord(c) == 127 for c in value)
                   for key, value in fields)):
        raise ValueError("Use unique ATS tracking query parameters with nonempty values.")
    return params


def apply_tracking_parameters(url, parameters):
    parts = urlsplit(url)
    if parts.scheme != "https":
        return url
    current = [(key, value) for key, value in parse_qsl(parts.query, keep_blank_values=True)
               if key not in parameters]
    return parts._replace(query=urlencode([*current, *parameters.items()])).geturl()


def partner_jobs(cur, jobs):
    """Only individually verified, still active referral routes qualify for disclosure."""
    ids = [int(j["id"]) for j in jobs if str(j.get("id", "")).isdigit()]
    if not ids:
        return set()
    cur.execute("""SELECT l.job_id FROM employer_apply_links l
                   JOIN organizations o ON o.id=l.org_id
                   JOIN jobs j ON j.id=l.job_id
                   WHERE l.job_id=ANY(%s) AND j.is_active AND l.verified_at IS NOT NULL
                     AND l.redirect_active AND o.is_active AND NOT o.suspended
                     AND 'employers'=ANY(o.workspaces)""", (ids,))
    return {row[0] for row in cur.fetchall()}


def save_target_link(conn, org_key, body):
    target = str(body.get("target_id") or "").strip()
    remove = body.get("remove") is True
    with conn.cursor() as cur:
        cur.execute("""SELECT o.id FROM organizations o
                       WHERE o.org_key=%s AND o.is_active AND NOT o.suspended
                         AND 'employers'=ANY(o.workspaces)
                         AND EXISTS(SELECT 1 FROM jobs WHERE target_id=%s)""", (org_key, target))
        org = cur.fetchone()
        if not org:
            raise ValueError("Choose a registered employer and an indexed target ID.")
        if remove:
            cur.execute("DELETE FROM employer_target_apply_links WHERE target_id=%s AND org_id=%s", (target, org[0]))
        else:
            params = tracking_parameters(str(body.get("parameters") or ""))
            cur.execute("""INSERT INTO employer_target_apply_links (target_id,org_id,parameters)
                           VALUES (%s,%s,%s) ON CONFLICT (target_id) DO UPDATE SET parameters=EXCLUDED.parameters
                           WHERE employer_target_apply_links.org_id=EXCLUDED.org_id""", (target, org[0], json.dumps(params)))
            if not cur.rowcount:
                raise ValueError("This target already has another organisation's link.")
    conn.commit()


def save_link(conn, org_key, actor, body):
    job_id = int(body.get("job_id") or 0)
    with conn.cursor() as cur:
        cur.execute("""SELECT o.id,j.url FROM organizations o CROSS JOIN jobs j
                       WHERE o.org_key=%s AND o.is_active AND NOT o.suspended
                         AND 'employers'=ANY(o.workspaces) AND j.id=%s""", (org_key, job_id))
        row = cur.fetchone()
        if not row:
            raise ValueError("Choose a registered employer and indexed job ID.")
        if body.get("remove") is True:
            cur.execute("""UPDATE employer_apply_links SET redirect_active=FALSE,updated_at=NOW(),
                             stopped_at=COALESCE(stopped_at,NOW())
                           WHERE job_id=%s AND org_id=%s""", (job_id, row[0]))
            conn.commit()
            return
        dest = str(body.get("url") or "")
        parsed, original = urlsplit(dest), urlsplit(row[1])
        if (len(dest) > 2048 or any(ord(c) < 33 or ord(c) > 126 or c == "\\" for c in dest)
                or parsed.scheme != "https" or parsed.netloc != original.netloc
                or parsed.path.rstrip("/") != original.path.rstrip("/")):
            raise ValueError("Use an HTTPS tracking URL on the indexed job's own host and path.")
        value = body.get("ashby_job_id")
        ashby_job_id = _role_id(value) if value else None
        frappe = bool(ashby_job_id and ashby_job_id.startswith("frappe:"))
        source_value = body.get("source_id")
        source_id = str(source_value).strip() if frappe and source_value else (_uuid(source_value) if source_value else None)
        if source_id and not ashby_job_id:
            raise ValueError("An ATS source needs a requisition.")
        if frappe and source_id and (len(source_id) > 140 or not source_id.isprintable()):
            raise ValueError("Enter a valid Frappe Job Applicant Source.")
        if ashby_job_id:
            cur.execute("SELECT 1 FROM employer_roles WHERE org_id=%s AND ashby_job_id=%s AND active",
                        (row[0], ashby_job_id))
            if not cur.fetchone():
                raise ValueError("Select a role enabled for this organisation.")
        fee = int(body.get("fee_minor") or 0) or None
        currency = str(body.get("currency") or "").strip().upper() or None
        if fee is not None and (fee < 1 or fee > 2_000_000_000 or not re.fullmatch(r"[A-Z]{3}", currency or "")):
            raise ValueError("Enter a positive fee in minor units and a three-letter currency.")
        terms = str(body.get("terms_ref") or "").strip()[:120] or None
        if fee is not None and not terms:
            raise ValueError("Record the signed pilot terms before enabling a fee.")
        verified = None
        posting_id = None
        positive, negative = body.get("positive_app"), body.get("negative_app")
        if positive or negative:
            if not (positive and negative and source_id and ashby_job_id):
                raise ValueError("Provide the ATS tracking URL, source ID and both control applications.")
            query = parse_qs(parsed.query, keep_blank_values=True)
            if frappe:
                if CLICK_FIELD in query:
                    raise ValueError("The click parameter is assigned per browser visit.")
                origin, _, _ = _frappe_connection(org_key, for_careers=True)
                public_origin = urlsplit(origin)
                if (public_origin.scheme != parsed.scheme or public_origin.netloc != parsed.netloc
                        or parsed.path.rstrip("/") not in {"/job_application", "/job_application/new"}
                        or query.get("job_title") != [ashby_job_id.removeprefix("frappe:")]
                        or query.get("source") != [source_id]):
                    raise ValueError("Use this Frappe site's job application URL with the exact opening and source.")
                posting_id = ashby_job_id
                positive, negative = ("frappe:" + str(app).removeprefix("frappe:") for app in (positive, negative))
            else:
                if parsed.hostname != "jobs.ashbyhq.com" or not query.get("utm_source"):
                    raise ValueError("Use a source-tagged Ashby tracking URL.")
                posting_id = _uuid(parsed.path.rstrip("/").removesuffix("/application").rsplit("/", 1)[-1])
            positive, negative = _application_id(positive), _application_id(negative)
            if positive == negative:
                raise ValueError("Use separate control applications.")
            samples = [_application_info(org_key, app) for app in (positive, negative)]
            if (any(sample.get("id") != expected or _job(sample) != ashby_job_id or not _submitted(sample)
                    or sample.get("appliedViaJobPostingId") != posting_id
                    for sample, expected in zip(samples, (positive, negative)))
                    or _source(samples[0]) != source_id or _source(samples[1]) == source_id):
                raise ValueError("The control submissions did not prove application source attribution.")
            verified = datetime.now(timezone.utc)
        cur.execute("""INSERT INTO employer_apply_links
                       (job_id,org_id,url,ashby_job_id,source_id,verified_at,verified_by,fee_minor,currency,terms_ref,ashby_posting_id)
                       VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                       ON CONFLICT (job_id) DO UPDATE SET
                         url=EXCLUDED.url,ashby_job_id=EXCLUDED.ashby_job_id,
                         source_id=EXCLUDED.source_id,verified_at=EXCLUDED.verified_at,
                         verified_by=EXCLUDED.verified_by,fee_minor=EXCLUDED.fee_minor,
                         currency=EXCLUDED.currency,terms_ref=EXCLUDED.terms_ref,
                         ashby_posting_id=EXCLUDED.ashby_posting_id,redirect_active=TRUE,stopped_at=NULL,updated_at=NOW()
                       WHERE employer_apply_links.org_id=EXCLUDED.org_id
                         AND employer_apply_links.verified_at IS NULL""",
                    (job_id, row[0], dest, ashby_job_id, source_id, verified,
                     actor if verified else None, fee, currency, terms, posting_id))
        if not cur.rowcount:
            raise ValueError("This posting already has a verified link or belongs to a different organisation.")
        # A newly verified source can apply to people already read, so the next sync reads everyone.
        cur.execute("UPDATE employer_roles SET ats_token=NULL WHERE org_id=%s AND ashby_job_id=%s",
                    (row[0], ashby_job_id))
    conn.commit()


def confirm_start(conn, seat, actor, body):
    app_id = _application_id(body.get("application_id"))
    start = date.fromisoformat(str(body.get("actual_start") or ""))
    if start > datetime.now(timezone.utc).date() or body.get("attested") is not True:
        raise ValueError("Attest that the applicant actually started on this date.")
    with conn.cursor() as cur:
        cur.execute("""SELECT 1 FROM employer_applications a
                       JOIN employer_roles r ON r.org_id=a.org_id AND r.ashby_job_id=a.ashby_job_id AND r.active
                       WHERE a.org_id=%s AND a.application_id=%s AND a.referral_verified""",
                    (seat["org_id"], app_id))
        if not cur.fetchone():
            raise ValueError("The application has no verified referral for this organisation.")
    conn.commit()
    live = _application_info(seat["org_key"], app_id, read_click=True)
    if live.get("id") != app_id:
        raise ProviderError("The ATS returned a different application.")
    if app_id.startswith("frappe:"):
        if str(live.get("status")).casefold() != "accepted":
            raise ValueError("Frappe HR does not show this application as accepted.")
        candidate_id = _frappe_started_employee(seat["org_key"], app_id, _role_id(_job(live)), start)
    else:
        if str(live.get("status")).casefold() != "hired":
            raise ValueError("Ashby does not show this application as hired.")
        candidate_id = _uuid((live.get("candidate") or {}).get("id") or live.get("candidateId"))
    with conn.cursor() as cur:
        cur.execute("""SELECT a.submitted_at,l.fee_minor,l.currency,l.terms_ref
                       FROM employer_applications a
                       JOIN employer_roles r ON r.org_id=a.org_id AND r.ashby_job_id=a.ashby_job_id AND r.active
                       JOIN employer_apply_links l ON l.org_id=a.org_id AND l.ashby_job_id=a.ashby_job_id
                         AND l.source_id=a.ats_source_id AND l.verified_at<=a.submitted_at
                         AND (l.stopped_at IS NULL OR a.submitted_at<l.stopped_at)
                         AND l.ashby_posting_id=%s
                       WHERE a.org_id=%s AND a.application_id=%s AND a.ashby_job_id=%s
                         AND a.ats_source_id=%s AND a.referral_verified AND l.fee_minor IS NOT NULL
                         AND l.terms_ref IS NOT NULL
                       FOR UPDATE OF a,l""", (live.get("appliedViaJobPostingId"), seat["org_id"], app_id, _job(live), _source(live)))
        matches = cur.fetchall()
        if len(matches) != 1 or start < matches[0][0].date():
            raise ValueError("The application has no unique verified referral with agreed terms.")
        if app_id.startswith("frappe:") and (_submitted(live) != matches[0][0] or
                not _click_matches(cur, seat["org_id"], live, matches[0][0])):
            raise ValueError("The ATS application no longer matches the original click.")
        _, fee, currency, terms = matches[0]
        cur.execute("""INSERT INTO employer_start_commissions
                       (org_id,application_id,candidate_id,actual_start,confirmed_by,fee_minor,currency,terms_ref)
                       VALUES (%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING""",
                    (seat["org_id"], app_id, candidate_id, start, actor, fee, currency, terms))
        if not cur.rowcount:
            cur.execute("""SELECT actual_start FROM employer_start_commissions
                           WHERE org_id=%s AND application_id=%s""", (seat["org_id"], app_id))
            prior = cur.fetchone()
            if not prior:
                raise ValueError("This candidate already has a confirmed start on another application.")
            if prior[0] != start:
                raise ValueError("A different start was confirmed. Ask Ops to review it.")
    conn.commit()


def settlement(conn, org_key, body=None):
    with conn.cursor() as cur:
        if body is not None:
            state = body.get("state")
            invoice = str(body.get("invoice_ref") or "").strip()[:120]
            if state not in ("payable", "disputed", "settled") or (state == "settled" and not invoice):
                raise ValueError("Settlement needs a valid state and invoice reference when paid.")
            cur.execute("""UPDATE employer_start_commissions c
                           SET state=%s,invoice_ref=%s,updated_at=NOW()
                           FROM organizations o WHERE c.org_id=o.id AND o.org_key=%s AND c.application_id=%s
                             AND (c.state<>'settled' OR (c.state=%s AND c.invoice_ref=%s))""",
                        (state, invoice or None, org_key, _application_id(body.get("application_id")), state, invoice))
            if not cur.rowcount:
                raise ValueError("Commission not found or already settled.")
        cur.execute("""SELECT application_id,actual_start,confirmed_at,fee_minor,currency,state,invoice_ref
                       FROM employer_start_commissions c JOIN organizations o ON o.id=c.org_id
                       WHERE o.org_key=%s ORDER BY confirmed_at DESC""", (org_key,))
        rows = _rows(cur)
    conn.commit()
    return rows
