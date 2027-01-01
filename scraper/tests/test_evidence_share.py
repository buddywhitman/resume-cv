"""An applicant's evidence: nothing reaches the employer before "share", and it can be taken back.
Needs PostgreSQL: set EMPLOYER_PILOT_TEST_DSN."""
import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).parent.parent))
sys.path.insert(0, str(Path(__file__).parent))

import account_deletion  # noqa: E402
import employer_pilot as pilot  # noqa: E402
import employer_queue as queue  # noqa: E402
import evidence_share as E  # noqa: E402
import work_evidence  # noqa: E402
from test_employer_pilot import Workspace  # noqa: E402

SECRET = "Rebuilt the ledger at my last job"
CLAIM = {"lane": "private", "text": SECRET, "note": "Under NDA"}
PROVEN = {"version": work_evidence.VERSION, "id": 7, "login": "ada", "items": [
    {"kind": "pull", "name": "up/lib PR 4", "title": "Bound the queue", "url": "https://github.com/up/lib/pull/4",
     "proof_url": "x", "backs": True, "skills": {}, "facts": [{
         "check": "merged_pull", "version": "github-2", "result": "yes", "fact": "Merged into up/lib on 7 Jun 2025",
         "source_url": "https://github.com/up/lib/pull/4", "observed_at": "2026-12-25T00:00:00+00:00"}]}]}


class Share(unittest.TestCase):
    def setUp(self):
        self.w = Workspace(self, people=3)
        with self.w.conn.cursor() as cur:
            cur.execute(work_evidence.SCHEMA_SQL)
        self.w.conn.commit()
        self.w.sync()
        self.app = next(iter(self.w.records))

    def ask(self, **fields):
        fields = fields or {"stage": "Application Review"}
        links = queue.write(self.w.conn, self.w.seats["analyst"], "actor",
                            {"action": "ask-evidence", "role": self.w.job, **fields}, None, "https://x.test")["links"]
        return {link["id"]: link["url"].split("#")[1] for link in links}

    def act(self, token, action, session=None, clerk=None, **fields):
        return E.act(self.w.conn, token, action, fields, session, clerk)

    def seen(self, app=None):
        """Everything the employer API returns about this person, as text."""
        app = app or self.app
        return json.dumps([self.w.view(view="applicant", app=app), self.w.view(decision="any", active="all"),
                           self.w.view("org_admin", view="export", app=app)], default=str)

    def status(self):
        return self.w.view(view="applicant", app=self.app)["shared"]["status"]

    def test_the_employer_sees_nothing_before_shared_in_any_status(self):
        self.assertEqual(self.status(), "not_asked")
        token = self.ask()[self.app]
        self.act(token, "open")
        _, key = self.act(token, "save", claims=[CLAIM])
        for status, word in E.EMPLOYER_STATUS.items():
            if status == "shared":
                continue
            with self.subTest(status):
                self.w.rows("UPDATE evidence_requests SET status=%s WHERE application_id=%s RETURNING 1", (status, self.app))
                self.assertNotIn(SECRET, self.seen())
                self.assertEqual(self.status(), word)
                self.assertNotIn("opened", json.dumps(self.w.view(view="applicant", app=self.app)["shared"], default=str))
        self.act(token, "share", key, claims=[CLAIM])
        self.assertIn(SECRET, self.seen())

    def test_opening_and_preparing_look_like_asked(self):
        token = self.ask()[self.app]
        before = self.w.view(view="applicant", app=self.app)["shared"]
        self.act(token, "open")
        self.act(token, "save", claims=[CLAIM])
        self.assertEqual(self.w.view(view="applicant", app=self.app)["shared"], before)

    def test_withdrawing_empties_the_next_response_and_keeps_only_a_hash_on_the_decision(self):
        token = self.ask()[self.app]
        _, key = self.act(token, "share", claims=[CLAIM])
        self.w.decide(self.app, "meet")
        self.act(token, "withdraw", key)
        self.assertNotIn(SECRET, self.seen())
        self.assertEqual(self.status(), "declined")
        self.assertEqual(len(self.w.rows("SELECT evidence_sha256 FROM employer_decisions WHERE kind='meet'")[0][0]), 64)
        self.assertEqual(self.w.rows("SELECT snapshot FROM evidence_requests WHERE application_id=%s", (self.app,)), [(None,)])

    def test_what_is_shared_is_frozen_and_is_what_was_previewed(self):
        token = self.ask()[self.app]
        saved, key = self.act(token, "save", claims=[CLAIM])
        self.act(token, "share", key, claims=[CLAIM])
        shared = self.w.view(view="applicant", app=self.app)["shared"]["evidence"]
        self.assertEqual(shared["claims"], saved["preview"]["claims"])
        self.act(token, "save", key, claims=[{**CLAIM, "text": "Edited later"}])
        self.assertNotIn("Edited later", self.seen())
        self.act(token, "share", key, claims=[{**CLAIM, "text": "Edited later"}])
        self.assertIn("Edited later", self.seen())

    def test_no_account_is_needed_to_read_answer_and_decline(self):
        token = self.ask()[self.app]
        page, _ = self.act(token, "open")
        self.assertEqual((page["employer"], page["role"], page["status"]), ("Fixture", "Engineer", "open"))
        page, _ = self.act(token, "decline")
        self.assertEqual((page["status"], self.status()), ("declined", "declined"))

    def test_the_link_is_a_key_held_by_the_first_browser_that_uses_it(self):
        token = self.ask()[self.app]
        self.assertNotIn(token, json.dumps(self.w.rows("SELECT row_to_json(e)::text FROM evidence_requests e")))
        _, key = self.act(token, "save", claims=[CLAIM], clerk="user_ada")
        with self.assertRaises(E.Locked) as locked:
            self.act(token, "open", "another browser entirely")
        self.assertEqual(json.loads(str(locked.exception)), {"employer": "Fixture", "role": "Engineer"})
        self.w.conn.rollback()
        self.assertEqual(self.act(token, "open", None, "user_ada")[0]["claims"][0]["text"], SECRET)    # signed in
        self.assertEqual(self.act(token, "open", key)[0]["claims"][0]["text"], SECRET)
        self.w.rows("UPDATE evidence_requests SET expires_at=NOW()-INTERVAL '1 minute' RETURNING 1")
        with self.assertRaisesRegex(ValueError, "expired"):
            self.act(token, "open", key)
        self.w.conn.rollback()
        with self.assertRaisesRegex(ValueError, "does not work"):
            self.act("guess", "open")

    def test_only_proven_work_is_backed_and_state_is_never_taken_from_the_browser(self):
        token = self.ask()[self.app]
        with self.w.conn.cursor() as cur:
            work_evidence.save(cur, "user_ada", PROVEN)
        self.w.conn.commit()
        forged = {"lane": "code", "text": "Tokio work", "link": "https://github.com/up/lib/pull/4", "state": "backed",
                  "facts": [{"check": "x", "fact": "Invented", "source_url": "x"}]}
        page, key = self.act(token, "save", claims=[forged, {**forged, "item": "up/lib PR 4"}])
        self.assertEqual([c["state"] for c in page["preview"]["claims"]], ["private", "private"])
        self.assertNotIn("Invented", json.dumps(page, default=str))
        page, _ = self.act(token, "save", key, "user_ada", claims=[{**forged, "link": "", "item": "up/lib PR 4"}])
        claim = page["preview"]["claims"][0]
        self.assertEqual((claim["state"], claim["facts"][0]["fact"]), ("backed", "Merged into up/lib on 7 Jun 2025"))

    def test_someone_elses_pull_request_asks_for_an_explanation_and_a_failure_does_not(self):
        with self.w.conn.cursor() as cur:
            work_evidence.save(cur, "user_ada", PROVEN)
        self.w.conn.commit()
        token = self.ask()[self.app]
        claim = {"lane": "code", "text": "Queue work", "link": "https://github.com/up/lib/pull/9"}
        def github(path):
            assert self.w.conn.info.transaction_status == 0, "a transaction is open during a provider call"
            return {"user": {"login": "grace", "id": 99}, "merged_at": None, "title": ""}
        with patch.object(pilot, "_github", github):
            page, key = self.act(token, "save", clerk="user_ada", claims=[claim])
        self.assertEqual(page["preview"]["claims"][0]["state"], "explain")
        with patch.object(pilot, "_github", side_effect=pilot.ProviderError("limit")):
            page, _ = self.act(token, "save", key, "user_ada", claims=[{**claim, "link": claim["link"] + "9"}])
        self.assertEqual(page["preview"]["claims"][0]["state"], "unchecked")

    def test_a_disputed_fact_carries_the_applicants_words(self):
        with self.w.conn.cursor() as cur:
            work_evidence.save(cur, "user_ada", PROVEN)
        self.w.conn.commit()
        token = self.ask()[self.app]
        self.act(token, "share", clerk="user_ada", claims=[{"lane": "code", "text": "Queue", "item": "up/lib PR 4",
                                                            "disputes": {"merged_pull": "It was June 6"}}])
        fact = self.w.view(view="applicant", app=self.app)["shared"]["evidence"]["claims"][0]["facts"][0]
        self.assertEqual(fact["dispute"], "It was June 6")

    def test_asking_is_for_everyone_at_a_stage_or_says_why_not(self):
        with self.assertRaises(pilot.FieldError):
            self.ask(application_id=self.app)
        self.assertEqual(set(self.ask(application_id=self.app, reason="Only referral so far")), {self.app})
        rest = self.ask()
        self.assertEqual(set(rest), set(self.w.records) - {self.app})
        with self.assertRaisesRegex(ValueError, "asked already"):
            self.ask()
        reasons = {row[0] for row in self.w.rows("SELECT reason FROM employer_decisions WHERE kind='ask'")}
        self.assertEqual(reasons, {"Only referral so far", "Everyone waiting at Application Review"})
        with self.assertRaises(PermissionError):
            queue.write(self.w.conn, self.w.seats["viewer"], "actor", {"action": "ask-evidence", "role": self.w.job}, None)

    def test_reuse_is_offered_to_the_same_account_only(self):
        first, second = list(self.w.records)[:2]
        tokens = self.ask()
        self.act(tokens[first], "share", clerk="user_ada", claims=[CLAIM])
        page, _ = self.act(tokens[second], "open", clerk="user_ada")
        self.assertEqual(page["previous"][0]["claims"][0]["text"], SECRET)
        self.assertEqual((page["claims"], page["status"]), ([], "open"))       # offered, never copied by itself
        self.assertEqual(self.act(tokens[second], "open", clerk="user_grace")[0]["previous"], [])

    def test_delete_account_deletion_and_retention_take_it_off_the_employers_screen(self):
        tokens = self.ask()
        apps = list(tokens)
        _, key = self.act(tokens[apps[0]], "share", claims=[CLAIM])
        self.act(tokens[apps[0]], "delete", key)
        self.assertNotIn(SECRET, self.seen(apps[0]))
        with self.assertRaises(ValueError):
            self.act(tokens[apps[0]], "open", key)
        self.w.conn.rollback()
        self.act(tokens[apps[1]], "share", clerk="user_ada", claims=[CLAIM])
        self.assertIn("evidence_requests", account_deletion.BY_CLERK_ID)
        self.w.rows("DELETE FROM evidence_requests WHERE clerk_id='user_ada' RETURNING 1")
        self.assertNotIn(SECRET, self.seen(apps[1]))
        self.act(tokens[apps[2]], "share", claims=[CLAIM])
        self.w.rows("SELECT employer_purge(%s,%s)", (self.w.org, [apps[2]]))
        self.assertEqual(self.w.rows("SELECT count(*) FROM evidence_requests WHERE application_id=%s", (apps[2],)), [(0,)])

    def test_consent_is_recorded_with_its_version_and_time(self):
        self.act(self.ask()[self.app], "share", claims=[CLAIM])
        version, at = self.w.rows("SELECT notice_version,notice_at FROM evidence_requests WHERE status='shared'")[0]
        self.assertEqual(version, E.NOTICE_VERSION)
        self.assertIsNotNone(at)

    def test_private_practice_lifecycle(self):
        import review_practice as practice
        token = self.ask()[self.app]
        with patch.object(practice.time, "time", return_value=500):
            started, key = self.act(token, "practice-start", extra=True)
        self.assertEqual(started["practice"]["deadline"], 3500)
        self.assertNotIn("explanation", json.dumps(started))
        self.assertNotIn("draft-1", json.dumps(started))
        with self.assertRaises(ValueError):
            self.act(token, "share", key, claims=[], include_practice=True)
        with patch.object(practice.time, "time", return_value=504):
            with self.assertRaises(ValueError):
                self.act(token, "practice-save", key, revision=0, answers=[[True], [], [], [-1]*3, []])
            answers = [[0, 2, 3, 5, 7], [2, 3, 5], [0, 2, 4], [0, 1, 2], [1, 3, 6]]
            saved, _ = self.act(token, "practice-save", key, revision=0, answers=answers)
            self.assertNotIn("explanation", json.dumps(saved))
            with self.assertRaises(ValueError):
                self.act(token, "practice-submit", key, revision=0, answers=answers)
            self.assertEqual(self.act(token, "open", key)[0]["practice"]["answers"], answers)
        # Late changes cannot replace the last saved answers.
        reply, _ = self.act(token, "practice-submit", key, revision=1, answers=[])
        result = reply["practice"]
        report = result["report"]
        self.assertEqual(report, practice.report(answers)[0])
        self.assertEqual([p["found"] for p in report["parts"]], [5, 3, 3, 3, 3])
        self.assertEqual((report["task"], report["key"]), (practice.TASK, practice.KEY))
        self.assertNotRegex(json.dumps(result), "percentile|rank|total")
        self.assertNotIn("practice", self.seen())
        self.act(token, "share", key, claims=[CLAIM])
        self.assertNotIn("practice", self.seen())
        self.act(token, "share", key, claims=[], include_practice=True)
        seen = self.seen()
        self.assertIn(practice.TASK, seen)
        self.assertNotRegex(seen, "explanation|dispatch.py|deadline")
        self.act(token, "withdraw", key)
        self.assertNotIn("practice", self.seen())
        self.act(token, "delete", key)
        self.assertFalse(self.w.rows("SELECT id FROM evidence_requests WHERE practice IS NOT NULL"))

    def test_bounds(self):
        token = self.ask()[self.app]
        for claims in ([CLAIM] * 6, [{**CLAIM, "lane": "social"}], [{**CLAIM, "text": " "}],
                       [{**CLAIM, "lane": "writing", "link": "javascript:alert(1)"}], "x"):
            with self.subTest(str(claims)[:40]), self.assertRaises(ValueError):
                self.act(token, "save", claims=claims)
            self.w.conn.rollback()


if __name__ == "__main__":
    unittest.main()
