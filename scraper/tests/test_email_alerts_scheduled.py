"""The email-alerts toggle (email_alert_state.enabled, set from /api/user/email-alerts and the
set_email_alerts MCP tool) only does something if run_due() is scheduled. It was not: the
crontab ran the digest, role alerts and reminders but never email_alerts.py, so switching the
toggle on never sent anything (13 December audit).
"""
import os
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CRONTAB = os.path.join(ROOT, "ops", "edge-node", "crontab")


@unittest.skipUnless(os.path.exists(CRONTAB), "crontab lives in the ops tree of the full checkout")
class TestEmailAlertsScheduled(unittest.TestCase):
    def setUp(self):
        self.lines = [l for l in open(CRONTAB, encoding="utf-8").read().splitlines()
                      if l.strip() and not l.lstrip().startswith("#")]

    def test_crontab_runs_email_alerts_daily(self):
        hit = [l for l in self.lines if "/app/email_alerts.py" in l]
        self.assertEqual(len(hit), 1, hit)
        fields = hit[0].split()
        self.assertEqual(fields[2:5], ["*", "*", "*"], "daily: due-ness is decided inside run_due")

    def test_it_runs_in_the_worker_which_has_the_resend_key_and_not_beside_the_web_server(self):
        hit = [l for l in self.lines if "/app/email_alerts.py" in l][0]
        self.assertIn("job-scraper-worker", hit)

    def test_every_user_facing_sender_has_a_schedule(self):
        for script in ("role_alerts.py", "digest_runner.py", "reminder_email.py", "email_alerts.py"):
            self.assertTrue(any("/app/" + script in l for l in self.lines), script)


if __name__ == "__main__":
    unittest.main()
