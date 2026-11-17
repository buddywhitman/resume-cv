"""The landing header collapses by measurement, not by breakpoint.

Translated nav labels are up to a third wider than the English ones they replace, so a
width chosen against English is wrong in most languages: measured at 1000px, the header
was three rows tall in 15 of the 16 offered languages and one row in Chinese.

fitLandingNav() measures instead, and the two ways it was wrong first are the cases in
tests/js/landing_nav_fit.test.js, which runs the function cut out of the live template.
"""
import unittest
from tests.test_client_scripts import TestClientScripts


class TestTheHeaderCollapsesWhenItStopsFitting(unittest.TestCase):
    def test_node_cases_pass(self):
        t = TestClientScripts()
        t.setUpClass()
        t.test_landing_nav_fit()


if __name__ == "__main__":
    unittest.main(verbosity=2)
