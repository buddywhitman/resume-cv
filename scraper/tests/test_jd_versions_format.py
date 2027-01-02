"""description_store's version format without a database: an old text stored as its difference from the newer one comes
back exactly, and an edit is named for what it changed. The database half is tests/test_jd_versions.py."""
import os
import random
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts", "audits"))

import description_store as ds  # noqa: E402

BASE = "\n".join([
    "About Acme Robotics",
    "We build warehouse robots used by retailers in 14 countries.",
    "What you will do",
    "- Design motion planning for fleets of mobile robots",
    "- Own the simulation stack end to end",
    "- Review code and mentor two junior engineers",
    "What we look for",
    "- 3+ years of C++ or Rust",
    "- Experience with ROS 2",
    "Pay: $120,000 - $150,000 a year",
    "This role is remote within the United States.",
    "We are unable to sponsor visas for this role.",
    "Acme is an equal opportunity employer.",
])


class Difference(unittest.TestCase):
    def test_small_edit_is_stored_small_and_rebuilds_exactly(self):
        new = BASE.replace("3+ years", "5+ years")
        delta = ds.encode(BASE, new)
        self.assertIsNotNone(delta)
        self.assertLess(len(delta), len(BASE) / 3)
        self.assertEqual(ds.decode(new, delta), BASE)

    def test_a_rewrite_is_stored_whole(self):
        other = "\n".join(f"Line {i} of a completely different posting about accounting." for i in range(12))
        self.assertIsNone(ds.encode(BASE, other))

    def test_lines_added_removed_and_reordered_rebuild(self):
        r = random.Random(7)
        for _ in range(200):
            lines = BASE.split("\n")
            new = lines[:]
            for _ in range(r.randint(1, 4)):
                op = r.choice("adm")
                i = r.randrange(len(new))
                if op == "a":
                    new.insert(i, f"- New requirement {r.randint(0, 99)}")
                elif op == "d" and len(new) > 3:
                    new.pop(i)
                else:
                    new[i], new[-1] = new[-1], new[i]
            new_text = "\n".join(new)
            delta = ds.encode(BASE, new_text)
            if delta is not None:
                self.assertEqual(ds.decode(new_text, delta), BASE)

    def test_text_that_looks_like_the_format_itself(self):
        old = '[0,3]\n"quoted"\n[1,2]\n' + BASE
        new = BASE + "\nOne more line"
        delta = ds.encode(old, new)
        if delta is not None:
            self.assertEqual(ds.decode(new, delta), old)


class Kinds(unittest.TestCase):
    def test_layout_only_is_format(self):
        new = BASE.replace("- Own the simulation stack end to end\n", "- Own the simulation stack end to end ")
        self.assertEqual(ds.classify(BASE, new)["kind"], "format")

    def test_one_line_is_an_edit_and_names_years(self):
        c = ds.classify(BASE, BASE.replace("3+ years", "5+ years"))
        self.assertEqual((c["kind"], c["added"], c["removed"]), ("edit", 1, 1))
        self.assertEqual(c["changes"], {"years": [["3+years"], ["5+years"]]})

    def test_pay_mode_and_sponsorship_are_named(self):
        new = (BASE.replace("$120,000 - $150,000", "$140,000 - $170,000")
               .replace("remote within the United States", "hybrid, three days in Boston")
               .replace("We are unable to sponsor visas", "We sponsor visas"))
        moved = ds.classify(BASE, new)["changes"]
        self.assertEqual(set(moved), {"pay", "work_mode", "sponsorship"})
        self.assertEqual(moved["work_mode"], [["remote"], ["hybrid"]])

    def test_most_lines_replaced_is_a_rewrite(self):
        new = "\n".join(BASE.split("\n")[:3] + [f"- Something else {i}" for i in range(10)])
        self.assertEqual(ds.classify(BASE, new)["kind"], "rewrite")

    def test_indian_pay_wording(self):
        f = ds.facts("CTC: 18-24 LPA\nRs. 45,000 per month stipend")
        self.assertTrue(any("lpa" in p for p in f["pay"]))


class SyntheticCorpus(unittest.TestCase):
    def test_a_month_of_edits_rebuilds_every_version(self):
        import jd_corpus_synth as synth
        posts = synth.corpus(400, seed=3)
        for day in range(1, 31):
            before = {p["fingerprint"]: p["text"] for p in posts}
            for fp, new in synth.edit_day(posts, day, rate=0.05, seed=day):
                old = before[fp]
                if ds.digest(old) == ds.digest(new):
                    continue
                delta = ds.encode(old, new)
                if delta is not None:
                    self.assertEqual(ds.decode(new, delta), old)
                self.assertIn(ds.classify(old, new)["kind"], ("format", "edit", "rewrite"))


if __name__ == "__main__":
    unittest.main()
