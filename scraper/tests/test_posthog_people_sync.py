"""sync_posthog_people.py: what goes to PostHog for names."""
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import sync_posthog_people as sync


class Cursor:
    def __init__(self, *results):
        self.results = list(results)

    def execute(self, *_):
        self.rows = self.results.pop(0)

    def fetchall(self):
        return self.rows


class PeopleSync(unittest.TestCase):
    def test_placeholder_names_fall_back_to_the_email(self):
        self.assertEqual(sync.person_props("User", "a@b.co"), {"email": "a@b.co", "name": "a@b.co"})
        self.assertEqual(sync.person_props("Asha", None), {"name": "Asha"})
        self.assertEqual(sync.person_props("", ""), {})

    def test_people_organisations_and_members_are_sent(self):
        cur = Cursor([("u1", "Asha", "a@b.co"), ("u2", "User", None)],
                     [(1, "acme", "Acme", "trial")], [("u1", "admin")])
        with mock.patch.object(sync.analytics, "identify") as identify, \
             mock.patch.object(sync.analytics, "capture") as capture:
            self.assertEqual(sync.sync(cur, True), (1, 1))
        identify.assert_called_once_with("u1", name="Asha", email="a@b.co")
        group, member = capture.call_args_list
        self.assertEqual(group.kwargs["$group_set"]["name"], "Acme")
        self.assertEqual(member.kwargs["$groups"], {"organization": "acme"})


class Deployed(unittest.TestCase):
    def test_the_deploy_ships_the_script_the_cron_runs(self):
        root = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..")
        with open(os.path.join(root, ".github", "workflows", "scraper-ci.yml"), encoding="utf-8") as f:
            shipped = f.read().split('FILES="', 1)[1].split('"', 1)[0].split()
        with open(os.path.join(root, "ops", "edge-node", "bin", "maintenance.sh"), encoding="utf-8") as f:
            self.assertIn("run posthog_people      10 sync_posthog_people.py", f.read())
        self.assertIn("sync_posthog_people.py", shipped)


if __name__ == "__main__":
    unittest.main()
