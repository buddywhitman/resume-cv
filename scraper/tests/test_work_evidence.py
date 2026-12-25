"""Work evidence (work_evidence.py): own public work only, and absence never counts against anyone."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import account_deletion  # noqa: E402
import work_evidence as E  # noqa: E402


def fake(url, token):
    if url.endswith("/user"):
        return {"login": "ada", "html_url": "https://github.com/ada"}
    if "/user/repos" in url:
        assert "affiliation=owner" in url and "visibility=public" in url
        return [{"language": "Python", "topics": ["kubernetes"]}, {"language": "Python"},
                {"language": "Go", "fork": True}, {"language": "Rust", "private": True}]
    assert "is%3Amerged" in url and "author%3Aada" in url
    return {"total_count": 7}


class Collect(unittest.TestCase):
    def test_forks_and_private_work_are_left_out(self):
        d = E.collect("t", http=fake)
        self.assertEqual((d["repos"], d["merged_prs"], d["languages"]), (2, 7, {"Python": 2}))

    def test_skills_are_backed_or_left_self_attested(self):
        rows = E.match(["python", "k8s", "Go", "Negotiation"], E.collect("t", http=fake))
        by = {r["skill"]: r for r in rows}
        self.assertEqual(by["python"]["state"], "corroborated")
        self.assertEqual(by["k8s"]["state"], "corroborated")
        self.assertEqual(by["Go"]["state"], "self_attested")     # only in a fork
        self.assertEqual(by["Negotiation"], {"skill": "Negotiation", "state": "self_attested", "proof": ""})
        self.assertEqual(rows[0]["state"], "corroborated")

    def test_account_deletion_covers_it(self):
        self.assertIn("work_evidence", account_deletion.BY_CLERK_ID)


if __name__ == "__main__":
    unittest.main()
