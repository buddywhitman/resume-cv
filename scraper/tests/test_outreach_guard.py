import unittest

from scripts.audits.outreach_guard import check


class GuardTests(unittest.TestCase):
    def test_refuses_repeats_hold_personal_and_free_mail(self):
        ok, bad = check(["Careers@Uni.ac.uk ", "careers@uni.ac.uk", "placement@amity.edu", "john.smith@uni.ac.uk",
                         "someone@gmail.com", "tpo@new.edu.in", "tpo@sent.edu.in"], ["tpo@sent.edu.in"])
        self.assertEqual(ok, ["careers@uni.ac.uk", "tpo@new.edu.in"])
        self.assertEqual(sorted(w for _, w in bad), ["already contacted", "already contacted", "free-mail domain",
                                                     "not a role mailbox", "on hold (MAHE/Amity)"])

    def test_daily_cap(self):
        ok, bad = check([f"careers@u{i}.edu" for i in range(5)], [], cap=3)
        self.assertEqual((len(ok), len(bad)), (3, 2))


if __name__ == "__main__":
    unittest.main()
