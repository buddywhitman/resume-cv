"""robots.txt is matched as RFC 9309 says: longest rule wins, Allow wins a tie, `*` and `$`
work. The standard library takes the first matching line, so `Disallow: /` followed by
`Allow: /careers` (Northrop, Starbucks, Keka, Eightfold) read as "everything forbidden".
No network."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import crawl_policy as cp  # noqa: E402


def allowed(robots, path):
    rp = cp.Robots9309()
    rp.parse(robots.splitlines())
    return rp.can_fetch(cp.BOT_NAME, "https://h.example" + path)


NORTHROP = "User-agent: *\nDisallow: /\nAllow: /$\nAllow: /careers\nAllow: /api/apply\n"


class LongestMatch(unittest.TestCase):
    def test_allow_after_blanket_disallow(self):
        self.assertTrue(allowed(NORTHROP, "/careers"))
        self.assertTrue(allowed(NORTHROP, "/careers/job/1?domain=x"))
        self.assertTrue(allowed(NORTHROP, "/"))

    def test_everything_else_stays_forbidden(self):
        self.assertFalse(allowed(NORTHROP, "/admin"))
        self.assertFalse(allowed(NORTHROP, "/jobs"))

    def test_blanket_disallow_alone_blocks(self):
        self.assertFalse(allowed("User-agent: *\nDisallow: /", "/careers"))

    def test_longer_disallow_beats_shorter_allow(self):
        r = "User-agent: *\nAllow: /careers\nDisallow: /careers/private"
        self.assertFalse(allowed(r, "/careers/private/x"))

    def test_tie_goes_to_allow(self):
        self.assertTrue(allowed("User-agent: *\nDisallow: /a\nAllow: /a", "/a"))

    def test_wildcard_and_end_anchor(self):
        r = "User-agent: *\nDisallow: /*/apply\nDisallow: /*.pdf$"
        self.assertFalse(allowed(r, "/job/1/apply"))
        self.assertFalse(allowed(r, "/x.pdf"))
        self.assertTrue(allowed(r, "/x.pdf.html"))

    def test_our_own_group_replaces_star(self):
        r = "User-agent: *\nDisallow:\n\nUser-agent: EmployedBot\nDisallow: /"
        self.assertFalse(allowed(r, "/careers"))

    def test_grouped_agents_share_rules(self):
        r = "User-agent: otherbot\nUser-agent: *\n\nDisallow: /x"
        self.assertFalse(allowed(r, "/x"))


if __name__ == "__main__":
    unittest.main()
