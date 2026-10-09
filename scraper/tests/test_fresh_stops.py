"""The "Posted within" slider moves between stops, not over 8,760 hours.

Linear, the rail is ~250px wide and one pixel was 35 hours: "today" and "this week" were
four pixels apart, and two thirds of the travel was spent choosing between eight and
twelve months. The handle now carries an index into FRESH_STOPS while state.f.fresh stays
in hours, and the cases in tests/js/fresh_stops.test.js guard that translation - run
against the function cut out of the live template.
"""
import unittest
from tests.test_client_scripts import TestClientScripts


class TestPostedWithinStops(unittest.TestCase):
    def test_node_cases_pass(self):
        t = TestClientScripts()
        t.setUpClass()
        t.test_fresh_stops()


if __name__ == "__main__":
    unittest.main(verbosity=2)
