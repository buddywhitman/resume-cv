"""Come-back letters: which one a person is due, what each says, and that none goes out twice."""
import os
import sys
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import activation_email as A
import apply_tracking
import mail_budget
import notify_events
from mail_budget import Person

NOW = datetime(2026, 12, 23, 6, 0, tzinfo=timezone.utc)
DAY = timedelta(days=1)


def account(**k):
    return A.Account(**{"clerk": "u1", "email": "a@example.com", "plan": "free", "created": NOW - 90 * DAY, "onboarded": True,
                        "last_digest": None, "applied": True, "busiest": 0, "matches": 0, **k})


def letter(quiet=5, sent=None, kept=0, **k):
    return A.letter(NOW, account(**k), Person(NOW - quiet * DAY, {n: [NOW - d * DAY for d in days] for n, days in (sent or {}).items()}), kept)


class Which(unittest.TestCase):
    def test_one_letter_each_and_the_personal_ones_first(self):
        new = NOW - 9 * DAY
        for want, k in (("tracker", dict(kept=2, busiest=10, applied=False)),
                        ("limit", dict(busiest=10)), ("limit", dict(busiest=3, matches=40)),
                        ("profile", dict(onboarded=False)), ("first_apply", dict(applied=False)),
                        ("new", dict(created=new)), ("dormant", dict(quiet=20)),
                        ("weekly", dict(quiet=1)), ("", dict(quiet=1, created=NOW - 2 * DAY))):
            self.assertEqual(letter(**k), want, k)

    def test_the_offer_is_only_for_free_accounts_that_met_the_limit(self):
        self.assertEqual(letter(busiest=10, plan="pro"), "weekly")
        self.assertEqual(letter(busiest=3, matches=12), "weekly")
        self.assertEqual(letter(busiest=10, sent={"limit": [20]}), "weekly")       # once a month
        self.assertEqual(letter(busiest=10, sent={"limit": [90, 50]}), "weekly")   # twice ever

    def test_weekly_is_for_those_without_a_weekly_digest(self):
        self.assertEqual(letter(quiet=1, plan="ultimate"), "")
        self.assertEqual(letter(quiet=1, last_digest=NOW - 5 * DAY), "")
        self.assertEqual(letter(quiet=1, sent={"weekly": [6]}), "")
        self.assertEqual(letter(quiet=1, sent={"weekly": [7]}), "weekly")

    def test_the_tracker_is_raised_once_a_week_by_either_job(self):
        self.assertEqual(letter(kept=1, quiet=4, sent={"reminder": [5]}), "")
        self.assertEqual(letter(kept=1, quiet=4, sent={"reminder": [8]}), "tracker")

    def test_not_on_top_of_a_digest_or_another_letter(self):
        self.assertEqual(letter(kept=1, last_digest=NOW - 2 * DAY), "")
        self.assertEqual(letter(kept=1, sent={"weekly": [3]}), "")

    def test_people_who_do_not_answer_hear_less_and_then_nothing(self):
        three = {"new": [60, 50], "dormant": [22]}
        self.assertEqual(letter(quiet=70, kept=1, sent=three), "tracker")
        self.assertEqual(letter(quiet=70, kept=1, sent={"new": [60, 50], "tracker": [10]}), "")
        six = {"tracker": [90, 80, 70, 60, 50, 40]}
        self.assertEqual(letter(quiet=100, kept=1, sent=six), "")
        self.assertEqual(letter(quiet=5, kept=1, sent=six), "tracker")             # they came back


class Words(unittest.TestCase):
    ROLES = [{"id": 7, "title": "R&D <Lead>", "company": "Acme", "url": "https://acme.test/7"},
             {"id": 8, "title": "SRE", "company": "Beta", "url": "https://beta.test/8"}]

    def test_every_letter_names_us_and_a_way_out(self):
        for kind in A.ORDER:
            roles = [] if kind in ("limit", "profile") else self.ROLES
            subject, text, page = A.render(kind, roles, account(busiest=10, matches=1234), kept=3)
            self.assertLess(len(subject), 90, kind)
            for s in (text, page):
                self.assertIn(mail_budget.POSTAL, s, kind)
                self.assertIn("/unsubscribe", s, kind)
                self.assertIn(f"utm_content={kind}", s, kind)
            self.assertNotIn("<Lead>", page)
            self.assertNotIn("\u2014", text)
            self.assertEqual("/go/7?s=activation_email" in text, bool(roles), kind)

    def test_the_offer_says_only_what_is_true_of_them(self):
        subject, text, _ = A.render("limit", [], account(busiest=10, matches=1234))
        self.assertIn("1,234", subject)
        self.assertIn("plans=1", text)
        subject, text, _ = A.render("limit", [], account(busiest=10, matches=4))
        self.assertIn("applications", subject)
        self.assertNotIn("matched", text)
        _, text, _ = A.render("limit", [], account(busiest=3, matches=40))
        self.assertNotIn("in one day", text)
        self.assertNotIn("used all", text)


class Send(unittest.TestCase):
    ROLES = Words.ROLES

    def _run(self, feed, pool, due=None):
        conn = mock.MagicMock()
        cur = conn.cursor.return_value.__enter__.return_value
        due = due or [("new", account(), [], Person(NOW - 5 * DAY, {}))]
        with mock.patch.object(A, "due_letters", return_value=due), mock.patch.object(A.analytics, "capture") as cap, \
                mock.patch.object(A.notification_prefs, "may_email", return_value=True):
            return A.run(conn, feed, now=NOW, pool=pool, sleep=lambda s: None), cur, cap

    def test_sends_once_and_records_it(self):
        pool = mock.Mock(left=5, **{"send.return_value": ("brevo", "id")})
        report, cur, cap = self._run(lambda c, n: self.ROLES, pool)
        self.assertEqual((report["sent"], report["by_letter"], report["via"]), (1, {"new": 1}, {"brevo": 1}))
        self.assertIn("List-Unsubscribe", pool.send.call_args[1]["headers"])
        self.assertTrue(any("INSERT INTO activation_sends" in c[0][0] for c in cur.execute.call_args_list))
        cap.assert_called_once()

    def test_nothing_to_show_or_no_room_sends_nothing(self):
        weekly = [("weekly", account(), [], Person(NOW - DAY, {}))]
        for feed, left, due, key in ((lambda c, n: [], 5, None, "no_matches"), (lambda c, n: self.ROLES, 0, None, "deferred"),
                                     (lambda c, n, since: self.ROLES, 5, weekly, "no_matches")):     # two is not a week's news
            pool = mock.Mock(left=left)
            report, _, _ = self._run(feed, pool, due)
            self.assertEqual(report[key], 1)
            pool.send.assert_not_called()

    def test_one_failure_does_not_stop_the_rest(self):
        pool = mock.Mock(left=5, **{"send.side_effect": [OSError("down"), ("resend", "x")]})
        p = Person(NOW - 5 * DAY, {})
        report, _, _ = self._run(lambda c, n: self.ROLES, pool, [("new", account(clerk=c), [], p) for c in "ab"])
        self.assertEqual((report["failed"], report["sent"]), (1, 1))

    def test_clicks_are_tracked_and_cron_runs_it(self):
        for surface in ("activation_email", "reminder_email"):
            self.assertIn(surface, apply_tracking.SURFACES)
            self.assertIn(surface, notify_events.PUSH_SURFACES)
        with open(os.path.join(os.path.dirname(__file__), "..", "..", "ops", "edge-node", "crontab"), encoding="utf-8") as f:
            self.assertIn("/app/activation_email.py", f.read())


if __name__ == "__main__":
    unittest.main()
