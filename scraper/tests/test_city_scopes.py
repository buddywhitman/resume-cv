"""The Location filter's country scoping (myCityScopes() in dashboard_template.html) —
see tests/js/city_scopes.test.js for the regression this guards: an authorised country
(work-auth) must never be dropped just because the user never touched the separate
abroad/relocation cascade for it.
"""
import unittest
from tests.test_client_scripts import TestClientScripts


class TestCityScopes(unittest.TestCase):
    def test_node_cases_pass(self):
        t = TestClientScripts()
        t.setUpClass()
        t.test_city_scopes()


if __name__ == "__main__":
    unittest.main(verbosity=2)
