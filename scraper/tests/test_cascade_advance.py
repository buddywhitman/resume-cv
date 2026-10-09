"""Ticking a country in onboarding used to throw you forward into the status column.

Measured in a real browser at 390px: opening a region scrolled the cascade to 344, and
ticking Brazil scrolled it on to 676 - the country column, with every other country in
that region, entirely off-screen. Picking two countries in one region meant swiping back
after each tick.

A region is navigation and nothing else, so opening one should carry you in. Ticking a
country is already a complete answer on its own (`authCountries()` reads country keys,
not statuses), so it should leave you where you are looking. The decision runs under node
against click() cut out of the live template - tests/js/cascade_advance.test.js.
"""
import unittest
from tests.test_client_scripts import TestClientScripts


class TestOnlyNavigationAdvancesTheCascade(unittest.TestCase):
    def test_node_cases_pass(self):
        t = TestClientScripts()
        t.setUpClass()
        t.test_cascade_advance()


if __name__ == "__main__":
    unittest.main(verbosity=2)
