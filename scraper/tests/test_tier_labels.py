"""The UI may only name plans that someone can actually buy.

There are three tiers — `PLAN_TIERS` in dashboard.py, the same three in dodo_payments.py's
prices, features and product ids, and the same three the webhook writes to `plan_tier`.
"Premium" was none of them, and it was the word on all three upgrade buttons and on the
label a paying user saw afterwards ("✓ Premium active"). A user could not match what the
button offered to anything on the pricing sheet, and a Pro subscriber was shown a
disabled button telling them they were done — with Ultimate still unsold.

Both halves are checked from source: the mapping has to cover exactly the server's tiers,
and no tier name may appear in the UI that the server does not know about.
"""
import os
import re
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRAPER = os.path.dirname(HERE)
TPL = open(os.path.join(SCRAPER, "dashboard_template.html"), encoding="utf-8").read()
DASH = open(os.path.join(SCRAPER, "dashboard.py"), encoding="utf-8").read()


def server_tiers():
    m = re.search(r"^PLAN_TIERS = \(([^)]*)\)", DASH, re.M)
    assert m, "PLAN_TIERS is not where this test expects it in dashboard.py"
    return re.findall(r'"(\w+)"', m.group(1))


def uncommented_lines():
    """Template lines with the HTML/JS comment lines dropped.

    Crude on purpose — a line whose first non-space characters open a comment is a
    comment. It is enough to tell an explanation of the old bug apart from a label that
    would ship, which is the only distinction this file needs.
    """
    for i, line in enumerate(TPL.split("\n"), 1):
        s = line.strip()
        if s.startswith("//") or s.startswith("<!--") or s.startswith("*"):
            continue
        yield i, line


class TestTheMappingCoversExactlyTheServersTiers(unittest.TestCase):
    def test_tier_name_handles_every_tier_and_invents_none(self):
        m = re.search(r"function tierName\(t\)\{([^}]*)\}", TPL)
        self.assertIsNotNone(m, "tierName() is gone — the mapping is inline again, which "
                                "is how it drifted from the server the first time")
        body = m.group(1)
        # Each tested branch pairs a tier with its display name; the last one is the
        # fallback. Checking the pairing, not just the set of names, is what catches the
        # two swapped — which would price a Pro subscriber's card at ₹799.
        pairs = re.findall(r't === "(\w+)" \? "(\w+)"', body)
        fallback = re.findall(r': "(\w+)";', body)
        for tier, label in pairs:
            self.assertEqual(tier.capitalize(), label,
                             "tierName() shows %r for the %r tier" % (label, tier))
        left = [t for t in server_tiers() if t not in [p[0] for p in pairs]]
        self.assertEqual(1, len(left),
                         "every tier but one needs its own branch; %r share the "
                         "fallback, so at least one of them is shown the wrong plan"
                         % left)
        self.assertEqual([left[0].capitalize()], fallback)


class TestNoPhantomPlanIsAdvertised(unittest.TestCase):
    def test_premium_appears_only_in_comments(self):
        bad = [(i, line.strip()[:90]) for i, line in uncommented_lines()
               if "Premium" in line]
        self.assertEqual([], bad,
                         "'Premium' is not a tier — PLAN_TIERS is %r. Lines: %r"
                         % (server_tiers(), bad))

    def test_the_top_tier_is_the_only_one_that_disables_its_own_upgrade_button(self):
        """A Pro user still has something to buy; only Ultimate is the end of the road."""
        m = re.search(r'\[\$\("pfUpgrade"\), \$\("pfUpgradeBanner"\)\][\s\S]{0,700}?\n  \}\);', TPL)
        self.assertIsNotNone(m, "the upgrade-button block moved; this test needs updating")
        block = m.group(0)
        self.assertIn('state.planTier === "ultimate"', block,
                      "the button's disabled state is keyed on something other than being "
                      "on the top tier — state.paid is true for Pro too, and that is what "
                      "told Pro subscribers they had nothing left to buy")
        self.assertIn("Get Ultimate", block,
                      "a paying Pro user is offered no way to reach Ultimate from here")


if __name__ == "__main__":
    unittest.main(verbosity=2)
