"""The ops console sign-in page: an account sign-in beside the password form, and a way to the
intelligence workspace. The exchange itself is refused without a verified admin session."""
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import dashboard  # noqa: E402


class AdminSignInPage(unittest.TestCase):
    def test_links_to_the_intelligence_workspace_and_keeps_the_password_form(self):
        page = dashboard.admin_login_page()
        self.assertIn('href="/?view=intel"', page)
        self.assertIn('action="/admin/login"', page)
        self.assertNotIn("__CLERK", page)

    def test_clerk_scripts_load_only_when_clerk_is_configured(self):
        with mock.patch.object(dashboard, "CLERK_PUBLISHABLE_KEY", ""):
            self.assertNotIn("clerk.browser.js", dashboard.admin_login_page())
        with mock.patch.object(dashboard, "CLERK_PUBLISHABLE_KEY", "pk_test_x"), \
                mock.patch.object(dashboard, "CLERK_FRONTEND_API", "clerk.example"):
            page = dashboard.admin_login_page("<p>err</p>")
        self.assertIn("https://clerk.example/npm/@clerk/clerk-js", page)
        self.assertIn("/admin/clerk-login", page)
        self.assertIn("<p>err</p>", page)

    def test_every_view_has_an_open_lead_panel(self):
        import re
        page = dashboard.ADMIN_PORTAL_HTML
        views = dict(re.findall(r'(\w+): "(\w+)"', re.search(r"var VIEW_OF = \{(.*?)\};", page, re.S).group(1)))
        leads = re.findall(r'"(\w+)"', re.search(r"var LEADS = \[(.*?)\]", page).group(1))
        self.assertEqual({views[x] for x in leads} | {"overview"}, set(views.values()))
        for x in leads:
            self.assertIn(f'panel("{x}"', page)


if __name__ == "__main__":
    unittest.main()
