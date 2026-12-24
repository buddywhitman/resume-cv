"""The ops console's pipelines: rows are validated before they are stored, a pasted CSV is all or
nothing, and an export cannot run as a spreadsheet formula."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import ops_crm as C  # noqa: E402


class Validation(unittest.TestCase):
    def test_a_row_takes_the_first_stage_of_its_pipeline(self):
        row = C.clean({"pipeline": "fundraising", "org": " Fund A "})
        self.assertEqual((row["org"], row["stage"]), ("Fund A", "research"))

    def test_bad_rows_say_what_is_wrong(self):
        for data in ({"pipeline": "x", "org": "A"}, {"pipeline": "sales"},
                     {"pipeline": "sales", "org": "A", "stage": "term_sheet"},
                     {"pipeline": "sales", "org": "A", "contact_email": "nope"},
                     {"pipeline": "sales", "org": "A", "source_url": "javascript:alert(1)"},
                     {"pipeline": "sales", "org": "A", "next_action_at": "tomorrow"}):
            with self.assertRaises(ValueError, msg=data):
                C.clean(data)


class Csv(unittest.TestCase):
    def test_import_is_all_or_nothing_and_names_the_line(self):
        with self.assertRaisesRegex(ValueError, "line 3"):
            C.from_csv("org,stage\nA,new\nB,bogus\n", "sales")
        rows = C.from_csv("\ufeffOrg,Stage\nA,demo\n", "sales")
        self.assertEqual(C.clean(rows[0])["stage"], "demo")

    def test_export_neutralises_formulas(self):
        out = C.to_csv([{"org": "=HYPERLINK(\"x\")", "stage": "new", "notes": "+1"}])
        self.assertIn("'=HYPERLINK", out)
        self.assertIn("'+1", out)


if __name__ == "__main__":
    unittest.main()
