"""The rules that keep a Brevo mistake from repeating (#227)."""
import datetime as dt
import inspect
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts", "audits"))
import brevo_outreach as b

NOW = dt.datetime(2027, 1, 4, 10, 0, tzinfo=b.IST)


def camp(name, hours_ago, sent, hard=0, spam=0):
    return {"name": name, "sent_at": NOW - dt.timedelta(hours=hours_ago), "sent": sent, "hard": hard, "complaints": spam}


class BrevoRules(unittest.TestCase):
    def test_nothing_can_resume_or_send_now(self):
        src = inspect.getsource(b)
        self.assertNotIn('"status": "queued"', src)
        self.assertNotIn("sendNow", src)

    def test_bouncing_segment_is_blocked_alone(self):
        blocked, _ = b.gate([camp("outreach-saas-x", 48, 35, hard=6), camp("outreach-fund-x", 48, 100, hard=1)], NOW)
        self.assertEqual(blocked, {"saas"})

    def test_complaint_or_unsettled_send_blocks_everything(self):
        self.assertIn("*", b.gate([camp("outreach-fund-x", 48, 100, spam=1)], NOW)[0])
        self.assertIn("*", b.gate([camp("outreach-fund-x", 2, 100)], NOW)[0])

    def test_plan_respects_caps_weekdays_and_lead_time(self):
        out = b.plan([f"a{i}" for i in range(250)], dt.date(2027, 1, 4), {dt.date(2027, 1, 5): 60}, NOW)
        self.assertEqual([(a.date().isoformat(), len(c)) for a, c in out],
                         [("2027-01-05", 40), ("2027-01-06", 100), ("2027-01-07", 100), ("2027-01-12", 10)])
        self.assertTrue(all(a - NOW >= dt.timedelta(hours=b.MIN_LEAD_HOURS) for a, _ in out))

    def test_fund_needs_verified_list_then_only_a_canary(self):
        self.assertEqual(b.allowance("fund", {"fund"}, set(), []), 0)
        self.assertEqual(b.allowance("fund", {"fund"}, {"x"}, []), b.CANARY)
        self.assertEqual(b.allowance("fund", {"fund"}, {"x"}, [camp("outreach-fund-canary-a", 48, 20, hard=2)]), 0)
        self.assertIsNone(b.allowance("fund", set(), {"x"}, []))
        self.assertIsNone(b.allowance("edu_abroad", {"fund"}, set(), []))

    def test_no_smtp_probing(self):
        self.assertNotIn("smtplib", inspect.getsource(b))


if __name__ == "__main__":
    unittest.main()
