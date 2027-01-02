"""Where a person's résumé text may and may not end up.

Pure functions and fake cursors, no database and no Sentry connection. dashboard.py needs
psycopg2 to import, so its parts are checked from the source, as test_resume_corpus does.
Every résumé below is made up.
"""
import os
import re
import sys
import threading
import types
import unittest
from collections import OrderedDict
from unittest import mock

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

import account_deletion  # noqa: E402
import data_export  # noqa: E402
import feed_index  # noqa: E402
import resume_corpus  # noqa: E402
import telemetry  # noqa: E402

FAKE_CV = ("Testy Fakeperson\nFlat 0, Nowhere Lane, Faketown 000000\n+00 00000 00000 | testy@example.com\n"
           "EXPERIENCE\nPretend Engineer, Example Widgets Ltd (2020 - 2024)\n"
           "Built an imaginary pipeline in Python that moved no real data at all.\n"
           "EDUCATION\nB.Tech in Imaginary Studies, Example Institute of Technology, 2016 - 2020\n"
           "SKILLS\nPython, SQL, Docker, Kubernetes\n")


def _src(name):
    with open(os.path.join(HERE, name), encoding="utf-8") as f:
        return f.read()


class FeedCacheHoldsNoResume(unittest.TestCase):
    def test_the_engine_cache_keeps_a_digest_of_the_key(self):
        key = feed_index._lru_key("user_x:" + FAKE_CV + ":prefs")
        self.assertRegex(key, r"^[0-9a-f]{64}$")
        self.assertNotIn("Fakeperson", key)
        self.assertEqual(key, feed_index._lru_key("user_x:" + FAKE_CV + ":prefs"))   # equal keys still meet
        self.assertNotEqual(key, feed_index._lru_key("user_x:" + FAKE_CV + ":prefs2"))
        feed_index._lru_key("lone surrogate \ud800")   # from JSON; must not raise

    def test_run_looks_up_by_the_digest(self):
        """A cached answer stored under the digest is found for the caller's raw key, so the
        store (which uses the same `key`) never holds the raw one."""
        eng = feed_index.Engine.__new__(feed_index.Engine)
        eng._lru, eng._lru_lock, eng._lru_bytes = OrderedDict(), threading.Lock(), 0
        ix = types.SimpleNamespace(loaded_at=1.0, alive=object())
        raw = "user_x:" + FAKE_CV
        cached = object()
        eng._lru[(feed_index._lru_key(raw), ix.loaded_at, id(ix.alive))] = (cached, 1)
        self.assertIs(eng.run(ix, {}, {"cache_key": raw}), cached)
        self.assertFalse(any("Fakeperson" in str(k) for k in eng._lru))

    def test_the_feed_identity_carries_a_digest_not_the_text(self):
        src = _src("dashboard.py")
        line = next(ln for ln in src.splitlines() if ln.strip().startswith('_feed_id = f"'))
        self.assertNotIn("{resume_text}", line)
        self.assertIn("{_resume_id}", line)
        self.assertIn('_resume_id = hashlib.sha256(resume_text.encode(', src)


class ProfileSyncKeepsTheResume(unittest.TestCase):
    def test_absent_or_blank_keeps_what_is_stored(self):
        for body in ({}, {"email": "a@example.com"}, {"resume_text": None}, {"resume_text": ""},
                     {"resume_text": "   \n\t"}, {"resume_text": "\x00"}, None, ["resume_text"]):
            self.assertIsNone(resume_corpus.profile_resume_text(body), body)

    def test_text_replaces_it_capped_and_without_nul(self):
        self.assertEqual(resume_corpus.profile_resume_text({"resume_text": "Py\x00thon"}), "Python")
        long = resume_corpus.profile_resume_text({"resume_text": "x" * 60_000})
        self.assertEqual(len(long), resume_corpus.RESUME_TEXT_MAX)

    def test_the_route_uses_it_and_null_keeps_the_column(self):
        src = _src("dashboard.py")
        route = src[src.index('elif path == "/api/user/profile":\n            clerk_id = self.resolve_clerk_id'):]
        route = route[:route.index("# 2b.")]
        self.assertIn("resume_text = resume_corpus.profile_resume_text(body)", route)
        self.assertIn("COALESCE(NULLIF(EXCLUDED.resume_text, ''), users.resume_text)", route)
        self.assertNotIn('body.get("resume_text", "")', route)


class _CorpusCursor:
    def __init__(self):
        self.sql = []
        self._row = None

    def execute(self, sql, params=None):
        self.sql.append((sql, params))
        self._row = ("Testy Fakeperson", "testy@example.com") if "FROM users" in sql else None

    def fetchone(self):
        return self._row


class CopyNeedsTheCurrentNotice(unittest.TestCase):
    def test_no_notice_or_an_old_one_stores_and_deletes_nothing(self):
        for notice in (None, "", "resume-copy-2026-12", "privacy-2020-01-01"):
            cur = _CorpusCursor()
            self.assertFalse(resume_corpus.keep(cur, "user_x", FAKE_CV, {}, "cv.pdf", notice=notice))
            self.assertEqual(cur.sql, [], notice)

    def test_the_notice_is_required(self):
        with self.assertRaises(TypeError):
            resume_corpus.keep(_CorpusCursor(), "user_x", FAKE_CV, {}, "cv.pdf")   # noqa

    def test_the_current_notice_stores_a_nameless_copy_under_that_version(self):
        cur = _CorpusCursor()
        kept = resume_corpus.keep(cur, "user_x", FAKE_CV, {"skills": ["python"]}, "cv.pdf",
                                  notice=resume_corpus.CONSENT_VERSION)
        self.assertTrue(kept)
        sql, params = next((s, p) for s, p in cur.sql if "INSERT INTO resume_corpus" in s)
        self.assertEqual(params[-1], resume_corpus.CONSENT_VERSION)
        for leak in ("Fakeperson", "testy@example.com", "00000 00000"):
            self.assertNotIn(leak, params[1])

    def test_the_version_is_the_privacy_notice_the_screen_shows(self):
        server = _src("dashboard.py")
        version = re.search(r'^PRIVACY_NOTICE_VERSION = "([^"]+)"', server, re.M).group(1)
        self.assertEqual(resume_corpus.CONSENT_VERSION, version)
        self.assertIn("resume_corpus.keep(cur, clerk_id, text, fields, filename, notice=notice)", server)


class _FakeSentry(types.ModuleType):
    VERSION = "2.35.2"

    def __init__(self):
        super().__init__("sentry_sdk")
        self.opts = None

    def init(self, **kw):
        self.opts = kw

    def set_tag(self, *a):
        pass


class SentryGetsNoLocals(unittest.TestCase):
    def test_init_turns_off_locals_and_bodies(self):
        fake = _FakeSentry()
        with mock.patch.dict(sys.modules, {"sentry_sdk": fake}), \
                mock.patch.object(telemetry, "SENTRY_DSN", "https://k@example.invalid/1"), \
                mock.patch.object(telemetry, "_initialised", False):
            self.assertTrue(telemetry.init_sentry("dashboard"))
        self.assertIs(fake.opts["include_local_variables"], False)
        self.assertEqual(fake.opts["max_request_body_size"], "never")
        self.assertIs(fake.opts["before_send"], telemetry._scrub)

    def test_scrub_drops_every_frames_locals(self):
        """The leak this closes: an exception under /api/jobs carried `u_row` (the résumé) and
        `_args`; under the import it carried `text` and `data`. None is a secret-looking name."""
        def frame(fn, **v):
            return {"function": fn, "lineno": 1, "vars": v}
        ev = {"exception": {"values": [{"type": "KeyError", "stacktrace": {"frames": [
                  frame("_do_GET", u_row=["free", FAKE_CV], user_prefs_str='{"cities":["x"]}'),
                  frame("_do_POST", text=FAKE_CV, data="JVBERi0xLjQK", body={"data_base64": "JVBERi0x"})]}}]},
              "threads": {"values": [{"stacktrace": {"frames": [frame("run", cv=FAKE_CV)]}}]}}
        out = telemetry._scrub(ev, None)
        blob = repr(out)
        for leak in ("Fakeperson", "JVBERi0", "cities"):
            self.assertNotIn(leak, blob)
        frames = out["exception"]["values"][0]["stacktrace"]["frames"]
        self.assertEqual([f["function"] for f in frames], ["_do_GET", "_do_POST"])   # the stack stays
        self.assertTrue(all("vars" not in f for f in frames))


class _UsersCursor:
    """users: 7 is canonical (user_a), 8 was merged into it (user_b), 9 into 8 (user_c)."""
    USERS = {7: ("user_a", None), 8: ("user_b", 7), 9: ("user_c", 8), 10: ("user_z", None)}
    TABLES = ("resume_corpus", "tracked_companies", "user_preferences")

    def __init__(self):
        self.sql = []
        self.description, self._rows = None, []

    def execute(self, sql, params=None):
        self.sql.append((" ".join(sql.split()), params))
        col = lambda *n: [types.SimpleNamespace(name=x) for x in n]   # noqa: E731
        if "information_schema.tables" in sql:
            self.description, self._rows = col("table_name"), [(t,) for t in self.TABLES]
        elif "to_regclass" in sql:
            self._rows = [(False,)]
        elif "merged_into = ANY" in sql:
            self.description = col("id", "clerk_id")
            self._rows = [(i, c) for i, (c, m) in self.USERS.items() if m in params[0]]
        elif sql.startswith("SELECT clerk_id FROM users WHERE id"):
            self._rows = [(self.USERS[params[0]][0],)]
        elif "SELECT email FROM users" in sql:
            self._rows = [("a@example.com",)]
        elif "FROM users WHERE id = ANY" in sql:
            self.description = col("clerk_id", "email", "name", "resume_text", "created_at")
            self._rows = [(self.USERS[i][0], "a@example.com", "A", "old cv", None) for i in params[0]]
        elif "FROM users WHERE id" in sql:
            self.description = col("email", "name", "resume_text")
            self._rows = [("a@example.com", "A", None)]
        elif "FROM resume_corpus" in sql:
            self.description = col("clerk_id", "body")
            self._rows = [(c, "nameless") for c in params[0] if c in ("user_b", "user_c")]
        else:
            self.description, self._rows = col("id"), []
        self.rowcount = len(self._rows)

    def fetchall(self):
        return self._rows

    def fetchone(self):
        return self._rows[0] if self._rows else None


class EveryIdentityOfThePerson(unittest.TestCase):
    def test_linked_identities_follow_merges_and_the_asker(self):
        ids, clerks = account_deletion.linked_identities(_UsersCursor(), 7, "user_b")
        self.assertEqual(ids, [7, 8, 9])
        self.assertEqual(clerks, ["user_a", "user_b", "user_c"])

    def test_deletion_reaches_every_identity_s_resume(self):
        """Signed in as the merged identity: the canonical one's résumé copy was left behind,
        and so was the merged row's users.resume_text."""
        cur = _UsersCursor()
        account_deletion.delete_data(cur, 7, "user_b")
        dels = [p for s, p in cur.sql if s.startswith("DELETE FROM resume_corpus")]
        self.assertEqual(dels, [(["user_a", "user_b", "user_c"],)])
        nulls = [p for s, p in cur.sql if s.startswith("UPDATE users SET resume_text = NULL")]
        self.assertEqual(nulls, [([7, 8, 9],)])
        self.assertFalse(any("user_z" in repr(p) or 10 in (p or ()) for _, p in cur.sql))

    def test_export_includes_them(self):
        data = data_export.collect(_UsersCursor(), 7, "user_a")
        self.assertEqual({r["clerk_id"] for r in data["resume_corpus"]}, {"user_b", "user_c"})
        self.assertEqual([r["clerk_id"] for r in data["linked_accounts"]], ["user_b", "user_c"])
        self.assertEqual(data["linked_accounts"][0]["resume_text"], "old cv")


class ReplaysDoNotRecordIt(unittest.TestCase):
    def test_the_copy_and_the_file_check_are_masked(self):
        app = _src(os.path.join("src", "app.js"))
        for marker in ('aria-labelledby="rcH"', 'id="obFileCheck"'):
            tag = app[app.rindex("<", 0, app.index(marker)):app.index(">", app.index(marker))]
            self.assertIn("ph-no-capture", tag, marker)
            self.assertIn('data-clarity-mask="true"', tag, marker)


if __name__ == "__main__":
    unittest.main()
