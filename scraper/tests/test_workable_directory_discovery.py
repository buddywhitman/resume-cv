"""Workable is read backwards, and these are the rules that make that safe.

Every other vendor directory names the slug and we ask the board who owns it. Workable's
names the employer and never the slug, so `harvest_workable` guesses the slug and proves
the identity from content. That inversion is exactly the shape of this codebase's six
recorded mis-resolutions (us-bancorp -> greenhouse `us`, galaxy_eye -> greenhouse
`galaxy`), all of which were live, populated, wrong boards — so the rejection cases below
matter more than the acceptance one:

  * a board that exists but advertises none of the employer's postings is NOT that
    employer, however healthy it looks;
  * a title two employers both use proves nothing and must not be probed on.

Plus the two measured facts about the endpoint that a rewrite would silently lose: the
cursor parameter is `pageToken` (passing back the response's own `nextPageToken` key name
returns page one for ever, with an unchanged token — a crawl that looks like it works),
and `limit` is capped at 20 (50 and 100 both 400).

No network: the two fetching functions are replaced, which is also what pins the URLs.
"""
import json
import os
import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import discover_ats_tenants as mod  # noqa: E402

SPEC = mod.VENDOR_DIRECTORIES["workable"]


def _page(jobs, token=None):
    return json.dumps({"jobs": jobs, "nextPageToken": token})


def _job(company, title):
    return {"title": title, "company": {"title": company}}


class TestTheDirectoryIsPagedTheWayTheEndpointActuallyPages(unittest.TestCase):
    def setUp(self):
        self.urls = []

    def _fetch(self, url, **kw):
        """Answers page two only to the parameter the real endpoint honours; anything
        else gets page one again, with the same token, exactly as jobs.workable.com
        does. The cap is what turns that into a failed assertion instead of a hung
        test — in production it is an endless crawl over the same twenty rows."""
        self.urls.append(url)
        if len(self.urls) > 5:
            return _page([])
        if "pageToken=tok-2" in url:
            return _page([_job("B Ltd", "Welder")])
        return _page([_job("A Ltd", "Machinist")], token="tok-2")

    def test_the_cursor_is_pagetoken_and_the_page_size_is_twenty(self):
        with mock.patch.object(mod, "fetch", self._fetch):
            batches = list(mod.directory_pages(SPEC["directory"], 0))
        self.assertEqual(len(batches), 2, "the walk did not advance past page one")
        self.assertEqual(len(self.urls), 2)
        self.assertIn("limit=20", self.urls[0])
        self.assertIn("&pageToken=tok-2", self.urls[1])

    def test_pages_bounds_the_walk(self):
        with mock.patch.object(mod, "fetch", self._fetch):
            batches = list(mod.directory_pages(SPEC["directory"], 1))
        self.assertEqual(len(batches), 1)

    def test_a_failed_page_ends_the_walk_instead_of_looping(self):
        def boom(url, **kw):
            raise OSError("502")
        with mock.patch.object(mod, "fetch", boom):
            self.assertEqual(list(mod.directory_pages(SPEC["directory"], 0)), [])


class TestASlugIsOnlyAcceptedWhenTheBoardProvesTheEmployer(unittest.TestCase):
    """The directory says who; the board has to agree it is them."""

    def _harvest(self, jobs, boards, throttle_after=None):
        """boards: {slug: (total, {titles})} — everything else 404s, as Workable does."""
        self.probed = []

        def board(tenant, **kw):
            if throttle_after is not None and len(self.probed) >= throttle_after:
                raise mod.Throttled(tenant)
            self.probed.append(tenant)
            return boards.get(tenant, (None, set()))

        with mock.patch.object(mod, "directory_pages", lambda *a, **k: iter([jobs])), \
                mock.patch.object(mod, "workable_board", board):
            return mod.harvest_workable("workable", SPEC)

    def test_a_board_advertising_the_employers_own_posting_is_accepted(self):
        got = self._harvest([_job("Acme Robotics", "Cryostat Technician")],
                            {"acme-robotics": (4, {"cryostat technician"})})
        self.assertEqual(got, {"acme-robotics"})
        self.assertEqual(mod._WORKABLE_EVIDENCE["acme-robotics"][0], "Acme Robotics")

    def test_a_live_board_with_none_of_those_postings_is_rejected(self):
        # The us-bancorp failure in miniature: 200, populated, and not this employer.
        got = self._harvest([_job("Acme Robotics", "Cryostat Technician")],
                            {"acme-robotics": (300, {"loan officer", "teller"})})
        self.assertEqual(got, set())

    def test_a_title_two_employers_share_is_not_evidence(self):
        got = self._harvest(
            [_job("Acme Robotics", "Software Engineer"),
             _job("Beta Foods", "Software Engineer")],
            {"acme-robotics": (9, {"software engineer"}),
             "beta-foods": (9, {"software engineer"})})
        self.assertEqual(got, set())
        # And no board was even asked: a shared title cannot become proof later.
        self.assertEqual(self.probed, [])

    def test_a_block_mid_harvest_keeps_what_was_already_proven(self):
        """A partial harvest is a smaller run, not a wrong one — and it must not be
        mistaken for a complete one that found nothing."""
        got = self._harvest(
            [_job("Acme Robotics", "Cryostat Technician"),
             _job("Beta Foods", "Brine Line Operator")],
            {"acme-robotics": (4, {"cryostat technician"}),
             "beta-foods": (7, {"brine line operator"})},
            throttle_after=1)
        self.assertEqual(got, {"acme-robotics"})

    def test_the_bare_first_word_is_never_tried(self):
        """`galaxy_eye` -> greenhouse `galaxy` -> Galaxy Digital. The candidate list this
        borrows from already refuses it; pinned here because a local candidate loop
        written later would not."""
        self._harvest([_job("Galaxy Eye", "Radar Payload Lead")], {})
        self.assertNotIn("galaxy", self.probed)


class TestASliceProbesFewerEmployersRatherThanReadingLessOfTheDirectory(unittest.TestCase):
    """`--pages` used to bound the directory read, which inverted the uniqueness guard:
    a title is "unique" only among the employers the read saw, so a SMALLER slice found
    MORE titles unique and accepted MORE boards on weaker evidence. The load-bearing
    clause in harvest_workable is "exactly one employer in the whole harvest", and the
    whole harvest has to actually be whole for it to mean anything."""

    def _harvest(self, batches, boards, pages):
        self.probed, self.asked_pages = [], None

        def directory_pages(url, pages_arg, **kw):
            self.asked_pages = pages_arg
            return iter(batches)

        def board(tenant, **kw):
            self.probed.append(tenant)
            return boards.get(tenant, (None, set()))

        with mock.patch.object(mod, "directory_pages", directory_pages), \
                mock.patch.object(mod, "workable_board", board):
            return mod.harvest_workable("workable", SPEC, pages)

    def test_the_directory_is_read_whole_even_for_a_one_employer_slice(self):
        self._harvest([[_job("Acme Robotics", "Cryostat Technician")]], {}, pages=1)
        self.assertEqual(self.asked_pages, 0, "the slice bounded the directory read")

    def test_a_collision_on_a_later_page_still_disqualifies_the_title(self):
        """The exact failure the old bound hid: page one alone makes "Software Engineer"
        look like Acme's signature, and page two shows every third board has one."""
        got = self._harvest(
            [[_job("Acme Robotics", "Software Engineer")],
             [_job("Beta Foods", "Software Engineer")]],
            {"acme-robotics": (9, {"software engineer"})}, pages=1)
        self.assertEqual(got, set())
        self.assertEqual(self.probed, [], "a shared title was probed as if it were proof")

    def test_the_slice_caps_employers_probed_and_takes_them_in_a_stable_order(self):
        jobs = [_job("Acme Robotics", "Cryostat Technician"),
                _job("Beta Foods", "Brine Line Operator"),
                _job("Zeta Mining", "Shotfirer")]
        first = self._harvest([jobs], {}, pages=2)
        self.assertEqual({p.split("-")[0].split("_")[0] for p in self.probed},
                         {"acme", "acmerobotics", "beta", "betafoods"})
        self.assertEqual(first, set())
        # Same slice next run, not whatever order the dict happened to yield.
        self._harvest([jobs], {}, pages=2)
        self.assertNotIn("zeta-mining", self.probed)


class TestBeingRefusedIsNotTheSameAsFindingNothing(unittest.TestCase):
    """Workable's own 429, measured 2026-09-22 after 27 probes in a few seconds: "You've
    sent too many requests too fast", still 429 a minute later. A run that reads that as
    "no boards exist" reports a clean zero for a blocked crawl."""

    def test_a_429_is_raised_after_retries_rather_than_read_as_absent(self):
        def blocked(req, timeout=None):
            raise urllib.error.HTTPError(req.full_url, 429, "Too Many Requests", {}, None)
        with mock.patch.object(mod.urllib.request, "urlopen", blocked), \
                mock.patch.object(mod.time, "sleep", lambda s: None):
            with self.assertRaises(mod.Throttled):
                mod.workable_board("acme-robotics")

    def test_a_404_is_absent_not_throttled(self):
        def missing(req, timeout=None):
            raise urllib.error.HTTPError(req.full_url, 404, "Not Found", {}, None)
        with mock.patch.object(mod.urllib.request, "urlopen", missing), \
                mock.patch.object(mod.time, "sleep", lambda s: None):
            self.assertEqual(mod.workable_board("nope-ltd"), (None, set()))

    def test_probes_are_paced(self):
        """The limit is on us, not on any one worker, so the gap is process-wide."""
        slept = []
        mod._PACE["last"] = 0.0
        with mock.patch.object(mod.time, "sleep", slept.append), \
                mock.patch.object(mod.time, "monotonic", lambda: 0.0), \
                mock.patch.object(mod.urllib.request, "urlopen",
                                  mock.MagicMock(side_effect=OSError)):
            mod.workable_board("acme-robotics")
        self.assertTrue(slept and slept[0] > 0, "probes fire back to back")


class TestVerifyReportsWhatTheRunCounts(unittest.TestCase):
    def setUp(self):
        mod._WORKABLE_EVIDENCE.clear()
        # Nothing here may reach the network. A verify that probes again would otherwise
        # sit through the real backoff (429, sleep 60, 429, sleep 120) and hang the suite
        # instead of failing it.
        probing = mock.patch.object(
            mod, "workable_board",
            mock.MagicMock(side_effect=AssertionError("verify probed the board")))
        probing.start()
        self.addCleanup(probing.stop)

    def test_ok_carries_the_name_the_directory_stated(self):
        mod._WORKABLE_EVIDENCE["acme-robotics"] = ("Acme Robotics", 4)
        self.assertEqual(mod.verify_workable(SPEC, "acme-robotics"),
                         ("ok", ("acme-robotics", "Acme Robotics", 4)))

    def test_a_slug_nothing_proved_is_not_written(self):
        self.assertEqual(mod.verify_workable(SPEC, "acme-robotics")[0], "error")

    def test_a_slug_proved_with_an_empty_board_is_not_written(self):
        mod._WORKABLE_EVIDENCE["acme-robotics"] = ("Acme Robotics", 0)
        self.assertEqual(mod.verify_workable(SPEC, "acme-robotics")[0], "error")

    def test_verify_does_not_probe_the_board_again(self):
        """Harvest's fetch IS the verification; asking twice doubles the requests against
        an endpoint that 429s on bursts, to re-learn what this run just measured."""
        mod._WORKABLE_EVIDENCE["acme-robotics"] = ("Acme Robotics", 4)
        self.assertEqual(mod.verify_workable(SPEC, "acme-robotics")[0], "ok")


class TestApplyWritesATargetTheScraperCanActuallyRun(unittest.TestCase):
    def test_the_written_entry_is_workable_api_with_the_stated_name(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "targets.json"
            path.write_text("[]", encoding="utf-8")
            argv = ["discover_ats_tenants.py", "--vendor", "workable", "--apply"]
            # The generic pair is stubbed too, so a run that falls back to it writes a
            # target with the wrong name instead of hitting the network or raising —
            # "workable went through the sitemap path" has to fail an assertion.
            with mock.patch.object(mod, "TARGETS_FILE", path), \
                    mock.patch.object(mod, "harvest", lambda *a, **k: {"generic-path"}), \
                    mock.patch.object(mod, "verify",
                                      lambda spec, t: ("ok", (t, "Generic Path", 1))), \
                    mock.patch.object(mod, "harvest_workable",
                                      lambda *a, **k: {"acme-robotics"}), \
                    mock.patch.object(mod, "verify_workable",
                                      lambda spec, t: ("ok", (t, "Acme Robotics", 4))), \
                    mock.patch.object(sys, "argv", argv):
                mod.main()
            written = json.loads(path.read_text(encoding="utf-8"))

        self.assertEqual(len(written), 1)
        t = written[0]
        self.assertEqual(t["name"], "Acme Robotics")
        self.assertEqual(t["scrape_method"], "workable_api")
        # The URL WorkableScraper parses its slug out of, and the page a human applies on.
        self.assertEqual(t["scrape_url"],
                         "https://apply.workable.com/api/v3/accounts/acme-robotics/jobs")
        self.assertEqual(t["careers_url"], "https://apply.workable.com/acme-robotics/")


if __name__ == "__main__":
    unittest.main()
