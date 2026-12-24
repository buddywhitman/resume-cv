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


if __name__ == "__main__":
    unittest.main()
