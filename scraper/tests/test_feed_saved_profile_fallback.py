"""A feed request whose profile has no answers must rank with the saved profile.

Reported 2026-11-06: signed-in people who picked Bengaluru got random roles and no "similar roles"
card. The browser sends its profile with every /api/jobs call; one rendered from defaults carries
no field, place or work authorisation, so the feed has no exact sections and no boundary.
"""
import json
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import dashboard  # noqa: E402

DEFAULTS = {"status": "Student", "cgpa": 7.5, "exp": [0, 3], "skills": [], "fields": [], "cities": [],
            "modes": [], "kinds": [], "pay": [0, 1000], "categories": [], "work_auth": {},
            "location_countries": [], "employment_types": ["full_time"], "routes": [], "other": {}}
SAVED = {**DEFAULTS, "cities": ["Bengaluru"], "location_countries": ["india"],
         "categories": ["engineering/software"], "work_auth": {"in": ["citizen"]}}


def saved(done=True, prefs=SAVED):
    return mock.patch.object(dashboard, "load_profile_preferences",
                             return_value={"onboarding_completed": done, "preferences": prefs})


class ProfileHasAnswers(unittest.TestCase):
    def test_client_defaults_have_no_answers(self):
        self.assertFalse(dashboard.profile_has_answers(DEFAULTS))

    def test_any_real_answer_counts(self):
        for key, val in (("cities", ["Bengaluru"]), ("location_countries", ["india"]),
                         ("categories", ["engineering/software"]), ("work_auth", {"in": ["citizen"]}),
                         ("skills", ["python"])):
            self.assertTrue(dashboard.profile_has_answers({**DEFAULTS, key: val}), key)

    def test_non_dict_is_no_profile(self):
        self.assertFalse(dashboard.profile_has_answers(None))
        self.assertFalse(dashboard.profile_has_answers([1]))


class FeedPrefsForRequest(unittest.TestCase):
    def test_defaults_only_profile_is_replaced_by_the_saved_one(self):
        with saved():
            out = dashboard.feed_prefs_for_request(json.dumps(DEFAULTS), object(), 7)
        self.assertEqual(json.loads(out)["cities"], ["Bengaluru"])

    def test_unparseable_profile_is_replaced_by_the_saved_one(self):
        with saved():
            out = dashboard.feed_prefs_for_request('{"cities": ["Beng', object(), 7)
        self.assertEqual(json.loads(out)["location_countries"], ["india"])

    def test_profile_with_answers_is_left_alone(self):
        sent = json.dumps({**DEFAULTS, "cities": ["Pune"]})
        with saved() as m:
            self.assertEqual(dashboard.feed_prefs_for_request(sent, object(), 7), sent)
        m.assert_not_called()

    def test_literal_empty_object_is_left_alone(self):
        # The onboarding match counter sends {} on purpose.
        with saved() as m:
            self.assertEqual(dashboard.feed_prefs_for_request("{}", object(), 7), "{}")
        m.assert_not_called()

    def test_unfinished_onboarding_does_not_substitute(self):
        sent = json.dumps(DEFAULTS)
        with saved(done=False):
            self.assertEqual(dashboard.feed_prefs_for_request(sent, object(), 7), sent)

    def test_saved_profile_without_answers_does_not_substitute(self):
        sent = json.dumps(DEFAULTS)
        with saved(prefs=DEFAULTS):
            self.assertEqual(dashboard.feed_prefs_for_request(sent, object(), 7), sent)

    def test_no_user_row_means_no_lookup(self):
        sent = json.dumps(DEFAULTS)
        with saved() as m:
            self.assertEqual(dashboard.feed_prefs_for_request(sent, object(), None), sent)
        m.assert_not_called()

    def test_no_saved_row(self):
        sent = json.dumps(DEFAULTS)
        with mock.patch.object(dashboard, "load_profile_preferences", return_value=None):
            self.assertEqual(dashboard.feed_prefs_for_request(sent, object(), 7), sent)


if __name__ == "__main__":
    unittest.main()
