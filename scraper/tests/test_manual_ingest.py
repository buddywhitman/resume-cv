"""Adding roles and boards by hand from the ops console (manual_ingest.py, #99)."""
import json
import os
import shutil
import tempfile
import unittest
import uuid
from pathlib import Path
from unittest import mock

import manual_ingest as M

ROOT = Path(__file__).resolve().parents[1]
MESSAGE = """*Hiring Alert*
Razorlabs is hiring for Backend Developer Intern
Location: Bengaluru (Hybrid)
Stipend: ₹30,000/month
Skills: Python, Django
Apply: https://razorlabs-jobs.com/careers/backend-intern
Contact: priya@razorlabs-jobs.com / +91 98765 43210"""
POSTING = """Senior Product Designer

About Linear Foods
Linear Foods builds kitchen software.

You will work from Berlin, Germany. 5+ years of experience in Figma.
We sponsor visas. Salary: €70,000 - €85,000 per year."""


def form_page(title, description, questions=("Full name",), payload=True):
    data = [None, [description, [[1, q, None, 0] for q in questions], None, None, None, None, None, None, title], "/forms", "File name"]
    head = f'<meta property="og:title" content="{title}"><meta property="og:description" content="{description}">'
    return head + (f"<script>var FB_PUBLIC_LOAD_DATA_ = {json.dumps(data)};</script>" if payload else "")


class Links(unittest.TestCase):
    def test_each_kind_of_link(self):
        for url, kind, vendor in (
                ("https://job-boards.greenhouse.io/stripe", "board", "greenhouse"), ("https://boards.greenhouse.io/stripe/jobs/12345", "board", "greenhouse"),
                ("https://jobs.lever.co/Acme/0f1e", "board", "lever"), ("https://jobs.ashbyhq.com/PostHog", "board", "ashby"),
                ("https://jobs.smartrecruiters.com/Visa/744", "board", "smartrecruiters"), ("https://apply.workable.com/zego/", "board", "workable"),
                ("https://nvidia.wd5.myworkdayjobs.com/en-US/NVIDIAExternalCareerSite", "board", "workday"), ("https://acme.bamboohr.com/careers", "board", "bamboohr"),
                ("https://forms.gle/abc", "form", None), ("https://docs.google.com/forms/d/e/x/viewform", "form", None),
                ("https://acme.ai/careers", "site", None), ("https://www.linkedin.com/jobs/view/1", "invalid", None), ("acme", "invalid", None),
                ("javascript:alert(1)", "invalid", None)):
            c = M.classify(url)
            self.assertEqual((c["kind"], c.get("vendor")), (kind, vendor), url)
        self.assertEqual(M.classify("https://jobs.ashbyhq.com/PostHog")["found"], "PostHog")     # some boards tell case apart

    def test_links_come_out_of_a_pasted_sheet_once(self):
        self.assertEqual(M.links_in('Acme,https://a.io/x,"https://b.io/y"\n1;https://a.io/x\n(https://c.io/z).'), ["https://a.io/x", "https://b.io/y", "https://c.io/z"])

    def test_an_empty_board_is_reported_and_one_we_read_is_not_offered_again(self):
        with mock.patch("targets_edit.verify", return_value=0):
            r = M.check_links({"urls": ["https://jobs.lever.co/nobody-here-99", "https://job-boards.greenhouse.io/stripe"]})["rows"]
        self.assertEqual([x["status"] for x in r], ["empty", "held"])

    def test_removing_a_board_leaves_every_other_line(self):
        src = (ROOT / "targets.json").read_bytes()
        ids = [t["id"] for t in json.loads(src)]
        import targets_edit
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "targets.json"
            for tid in (ids[0], ids[700], ids[-1]):
                p.write_bytes(src)
                self.assertEqual(targets_edit.remove_items([tid, "no-such-board"], p), [tid])
                left = p.read_bytes()
                self.assertEqual([t["id"] for t in json.loads(left)], [i for i in ids if i != tid])
                gone = len(json.dumps(next(t for t in json.loads(src) if t["id"] == tid), indent=2, ensure_ascii=False).split("\n"))
                self.assertEqual(src.count(b"\n") - left.count(b"\n"), gone, tid)


class ReadingText(unittest.TestCase):
    def test_a_chat_message(self):
        r = M.read_role({"text": MESSAGE})
        f = r["fields"]
        self.assertEqual((f["title"], f["company"], f["location"], f["work_arrangement"], f["url"]),
                         ("Backend Developer Intern", "Razorlabs", "Bengaluru", "hybrid", "https://razorlabs-jobs.com/careers/backend-intern"))
        self.assertEqual(r["problems"], {})
        self.assertEqual((r["tags"]["countries"], r["tags"]["pay"]), (["india"], "INR 30,000 a month"))
        self.assertIn("experience", r["not_stated"])        # never made up

    def test_a_description_with_no_labels(self):
        r = M.read_role({"text": POSTING})
        self.assertEqual((r["fields"]["title"], r["fields"]["company"], r["tags"]["countries"]), ("Senior Product Designer", "Linear Foods", ["de"]))
        self.assertEqual(list(r["problems"]), ["url"])
        self.assertEqual((r["tags"]["experience"], r["tags"]["sponsorship"]), ("5+ years", "Offered"))

    def test_corrections_win_and_are_read_again(self):
        r = M.read_role({"text": POSTING, "fields": {"url": "https://linearfoods.com/jobs/designer-7", "location": "Toronto, Canada", "work_arrangement": "remote"}})
        self.assertEqual((r["problems"], r["tags"]["countries"], r["fields"]["work_arrangement"]), ({}, ["ca"], "remote"))

    def test_text_that_is_no_job_says_what_is_missing(self):
        self.assertEqual(set(M.read_role({"text": "Please see attached. Thanks!"})["problems"]), {"title", "company", "location", "url"})
        with self.assertRaises(M.Refused):
            M.read_role({"text": "  "})

    def test_a_link_to_a_job_site_or_a_general_page_is_refused(self):
        for url in ("https://www.linkedin.com/jobs/view/1", "https://linearfoods.com/careers"):
            self.assertIn("url", M.read_role({"text": POSTING, "fields": {"url": url}})["problems"], url)

    def test_phone_and_email_from_a_message_are_not_stored(self):
        f = M.read_role({"text": MESSAGE})["fields"]
        d = M._posting(f).description
        self.assertNotIn("priya@", d)
        self.assertNotIn("98765", d)
        self.assertIn("30,000", d)


class Forms(unittest.TestCase):
    URL = "https://docs.google.com/forms/d/e/1FAIp-Q_x/viewform?usp=send_form"

    def test_title_text_and_questions(self):
        page = form_page("Virtual Assistant Job Application", "Hello! Pro Sulum LLC is looking to hire assistants. Remote, United States", ("Full name", "Notice period"))
        with mock.patch.object(M, "_get_form", return_value=(self.URL, page)):
            r = M.read_role({"form_url": "https://forms.gle/abc"})
        self.assertEqual((r["fields"]["title"], r["fields"]["company"], r["fields"]["url"]),
                         ("Virtual Assistant", "Pro Sulum LLC", "https://docs.google.com/forms/d/e/1FAIp-Q_x/viewform"))
        self.assertEqual((r["questions"], r["source"]), (["Full name", "Notice period"], "google_form"))

    def test_without_the_payload_the_page_header_is_read(self):
        self.assertEqual(M.parse_form(self.URL, form_page("Nurse", "Dubai", payload=False))["description"], "Dubai")

    def test_a_closed_form_is_refused(self):
        for url, page in ((self.URL.replace("viewform", "closedform"), "<p>x</p>"), (self.URL, "<div>The form X is no longer accepting responses.</div>")):
            with self.assertRaisesRegex(M.Refused, "no longer accepting"):
                M.parse_form(url, page)

    def test_the_daily_check_closes_a_role_whose_form_closed(self):
        import liveness as L
        self.assertEqual(L.classify_page(self.URL, 200, self.URL.replace("viewform", "closedform"), "")[0], L.CLOSED)
        self.assertEqual(L.classify_page(self.URL, 200, self.URL, "The form X is no longer accepting responses")[0], L.SUSPECT)
        self.assertEqual(L.classify_page(self.URL, 200, self.URL, form_page("Nurse", "Dubai"))[0], L.OPEN)

    def test_only_googles_own_form_hosts_are_opened(self):
        for u in ("https://evil.com/forms.gle/x", "http://169.254.169.254/", "https://docs.google.com/document/d/1"):
            with self.assertRaises(M.Refused):
                M.read_role({"form_url": u})


class Console(unittest.TestCase):
    def test_the_child_process_answers_and_its_refusals_reach_the_operator(self):
        env = {k: v for k, v in os.environ.items() if k != "DATABASE_URL"}
        with mock.patch.dict(os.environ, {**env, "SKIP_DB_POOL": "true"}, clear=True):
            self.assertEqual(M.run("read_role", {"text": MESSAGE})["fields"]["company"], "Razorlabs")
            with self.assertRaisesRegex(M.Refused, "Paste the job description"):
                M.run("read_role", {"text": ""})
        with self.assertRaises(M.Refused):
            M.run("drop_everything", {})

    def test_the_web_process_never_imports_the_scraper(self):
        head = (ROOT / "manual_ingest.py").read_text(encoding="utf-8").split("\nclass Refused")[0]
        self.assertNotIn("import scraper", head.split('"""', 2)[2])


@unittest.skipUnless(os.getenv("DATABASE_URL"), "needs Postgres")
class Stored(unittest.TestCase):
    OPEN = {"state": "open"}

    def setUp(self):
        import psycopg2
        import db_schema
        self.conn = psycopg2.connect(os.environ["DATABASE_URL"])
        with self.conn.cursor() as cur:
            cur.execute("SELECT to_regclass('jobs')")
            if cur.fetchone()[0] is None:
                cur.execute(db_schema.JOBS_SCHEMA_SQL)
            cur.execute(db_schema.JOB_LIVENESS_SQL)
            cur.execute(M.SCHEMA_SQL)
        self.conn.commit()
        self.tag = uuid.uuid4().hex[:8]
        self.dir = tempfile.mkdtemp()

    def tearDown(self):
        self.conn.rollback()
        with self.conn.cursor() as cur:
            cur.execute("DELETE FROM manual_roles WHERE admin_id = %s", (self.tag,))
            cur.execute("DELETE FROM manual_ingest_audit WHERE admin_id = %s", (self.tag,))
            cur.execute("DELETE FROM job_roles WHERE job_id IN (SELECT id FROM jobs WHERE url LIKE %s)", (f"%{self.tag}%",))
            cur.execute("DELETE FROM jobs WHERE url LIKE %s", (f"%{self.tag}%",))
            cur.execute("DELETE FROM coverage_requests WHERE name LIKE %s", (f"%{self.tag}%",))
        self.conn.commit()
        self.conn.close()
        shutil.rmtree(self.dir)

    def q(self, sql, *a):
        with self.conn.cursor() as cur:
            cur.execute(sql, a)
            return cur.fetchall()

    def fields(self, **kw):
        return {**M.parse_text(MESSAGE), "text": MESSAGE, "company": f"Razor {self.tag}", "url": f"https://razorlabs-jobs.com/careers/backend-{self.tag}", **kw}

    def test_a_role_is_stored_attributed_and_taken_back(self):
        d = M.add_role(self.conn, {"admin_id": self.tag, "fields": self.fields()}, probe=self.OPEN)
        row = self.q("SELECT j.target_id, j.is_active, j.location_scope, j.work_arrangement, m.source, m.admin_id FROM jobs j JOIN manual_roles m ON m.job_id = j.id WHERE j.id = %s", d["job_id"])
        self.assertEqual(row, [("manual", True, "india", "hybrid", "manual_paste", self.tag)])
        b = next(x for x in M.batches(self.conn)["batches"] if x["batch_id"] == d["batch_id"])
        self.assertEqual((b["roles_indexed"], b["job_id"], b["reverted_at"]), (1, d["job_id"], None))
        with self.assertRaisesRegex(M.Refused, "Already listed"):
            M.add_role(self.conn, {"admin_id": self.tag, "fields": self.fields()}, probe=self.OPEN)
        self.conn.rollback()
        self.assertEqual(M.revert(self.conn, {"admin_id": self.tag, "batch_id": d["batch_id"]})["roles_closed"], 1)
        self.assertEqual(self.q("SELECT is_active, closed_reason FROM jobs WHERE id = %s", d["job_id"]), [(False, "manual_revert")])
        with self.assertRaisesRegex(M.Refused, "already undone"):
            M.revert(self.conn, {"admin_id": self.tag, "batch_id": d["batch_id"]})
        self.conn.rollback()
        again = M.add_role(self.conn, {"admin_id": self.tag, "fields": self.fields()}, probe=self.OPEN)      # added by mistake, undone, wanted after all
        self.assertEqual((again["job_id"], self.q("SELECT is_active FROM jobs WHERE id = %s", d["job_id"])), (d["job_id"], [(True,)]))

    def test_a_closed_page_or_a_role_the_board_took_down_is_not_listed(self):
        with self.assertRaisesRegex(M.Refused, "closed"):
            M.add_role(self.conn, {"admin_id": self.tag, "fields": self.fields()}, probe={"state": "closed"})
        d = M.add_role(self.conn, {"admin_id": self.tag, "fields": self.fields()}, probe=self.OPEN)
        with self.conn.cursor() as cur:
            cur.execute("UPDATE jobs SET is_active = FALSE, target_id = 'razor-board' WHERE id = %s", (d["job_id"],))
        self.conn.commit()
        with self.assertRaisesRegex(M.Refused, "stays closed"):
            M.add_role(self.conn, {"admin_id": self.tag, "fields": self.fields()}, probe=self.OPEN)

    def test_boards_are_written_once_and_removed_with_their_roles(self):
        t = Path(self.dir) / "targets.json"
        t.write_text(json.dumps([{"id": "other", "name": "Other", "scrape_method": "lever_api", "scrape_url": "https://api.lever.co/v0/postings/other?mode=json"}], indent=2) + "\n")
        items = [{"url": "https://jobs.lever.co/razor", "name": "Razor"}, {"url": "https://jobs.lever.co/razor/1", "name": "Razor"}, {"url": f"https://{self.tag}.io/careers", "name": "Site"}]
        with mock.patch("targets_edit.verify", return_value=7):
            d = M.add_boards(self.conn, {"admin_id": self.tag, "items": items}, t)
        self.assertEqual([r["status"] for r in d["rows"]], ["added", "held", "queue"])
        new = json.loads(t.read_text())[-1]
        self.assertEqual((new["id"], new["discovered_from"], new["scrape_method"]), ("razor", "ops_console_manual_import", "lever_api"))
        self.assertEqual(self.q("SELECT COUNT(*) FROM coverage_requests WHERE domain = %s", f"{self.tag}.io"), [(1,)])
        back = M.revert(self.conn, {"admin_id": self.tag, "batch_id": d["batch_id"]}, t)
        self.assertEqual((back["boards_removed"], [x["id"] for x in json.loads(t.read_text())]), (["razor"], ["other"]))


if __name__ == "__main__":
    unittest.main()
