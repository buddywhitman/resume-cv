"""Workable is read backwards, and these are the rules that make that safe.

Every other vendor directory names the slug and we ask the board who owns it. Workable's
names the employer and never the slug, so `harvest_workable` guesses the slug and proves
the identity from content. That inversion is exactly the shape of this codebase's six
recorded mis-resolutions (us-bancorp -> greenhouse `us`, galaxy_eye -> greenhouse
`galaxy`), all of which were live, populated, wrong boards - so the rejection cases below
matter more than the acceptance one:

  * a board that exists but states a different employer's name is NOT that employer,
    however healthy it looks;
  * a board that states no name at all (og:title "Current Openings") proves nothing.

Plus the two measured facts about the endpoint that a rewrite would silently lose: the
cursor parameter is `pageToken` (passing back the response's own `nextPageToken` key name
returns page one for ever, with an unchanged token - a crawl that looks like it works),
and `limit` is capped at 20 (50 and 100 both 400).

No network: the two fetching functions are replaced, which is also what pins the URLs.
"""
import builtins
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
        self.slept = []
        napping = mock.patch.object(mod.time, "sleep", self.slept.append)
        napping.start()
        self.addCleanup(napping.stop)
        mod._PACE["last"] = 0.0

    def _fetch(self, url, **kw):
        """Answers page two only to the parameter the real endpoint honours; anything
        else gets page one again, with the same token, exactly as jobs.workable.com
        does. The cap is what turns that into a failed assertion instead of a hung
        test - in production it is an endless crawl over the same twenty rows."""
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
        blocked = urllib.error.HTTPError("u", 429, "Too Many Requests", {}, None)
        for boom in (OSError("502"), blocked):
            def fails(url, _e=boom, **kw):
                raise _e
            with mock.patch.object(mod, "fetch", fails), \
                    mock.patch.object(builtins, "print") as said:
                self.assertEqual(list(mod.directory_pages(SPEC["directory"], 0)), [])
            # Counted from zero, a block on the very first request reported "page 0" -
            # the one line an operator reads to tell a block from an empty directory.
            said = " ".join(str(a) for c in said.call_args_list for a in c.args)
            self.assertIn("page 1", said, boom)
        self.assertIn("THROTTLED", said, "a 429 must not read as a generic failure")

    def test_the_directory_read_is_paced_like_every_other_request(self):
        """Page 150 coming back 429 and staying 429 for four minutes was us: board
        probes were paced and this walk was not, so it went out at socket speed."""
        with mock.patch.object(mod, "fetch", self._fetch), \
                mock.patch.object(mod.time, "monotonic", lambda: 0.0):
            list(mod.directory_pages(SPEC["directory"], 0))
        self.assertEqual(len(self.slept), 2, "a directory page went out unpaced")
        self.assertTrue(all(s > 0 for s in self.slept))


class TestASlugIsOnlyAcceptedWhenTheBoardProvesTheEmployer(unittest.TestCase):
    """The directory says who; the board has to agree it is them."""

    def setUp(self):
        self.slept = []
        napping = mock.patch.object(mod.time, "sleep", self.slept.append)
        napping.start()
        self.addCleanup(napping.stop)
        # harvest_workable adaptively slows _PACE["gap"] on a real block, and that is
        # process-wide state - reset it after every test so a throttled test here does
        # not leave the next test (or the pacing tests above) running at a slower rate.
        self.addCleanup(lambda: mod._PACE.update(gap=mod._PACE_BASE_GAP, last=0.0))

    def _harvest(self, jobs, boards, throttle_after=None):
        """boards: {slug: (total, "Stated Name")} - everything else 404s, as Workable
        does. "" is a board that states no name, which is what the generic "Current
        Openings" page reduces to."""
        self.probed = []

        def board(tenant, **kw):
            if throttle_after is not None and len(self.probed) >= throttle_after:
                raise mod.Throttled(tenant)
            self.probed.append(tenant)
            return boards.get(tenant, (None, ""))[0], set()

        with mock.patch.object(mod, "directory_pages", lambda *a, **k: iter([jobs])), \
                mock.patch.object(mod, "workable_board", board), \
                mock.patch.object(mod, "workable_org_name",
                                  lambda t, **k: boards.get(t, (None, ""))[1]):
            return mod.harvest_workable("workable", SPEC)

    def test_a_board_stating_the_employers_own_name_is_accepted(self):
        got = self._harvest([_job("Acme Robotics", "Cryostat Technician")],
                            {"acme-robotics": (4, "Acme Robotics")})
        self.assertEqual(got, {"acme-robotics"})
        self.assertEqual(mod._WORKABLE_EVIDENCE["acme-robotics"][0], "Acme Robotics")

    def test_the_match_survives_the_employers_own_capitalisation(self):
        """JOEY Restaurants in the directory, "Joey Restaurants" on the board. The same
        employer writing its name two ways is not two employers."""
        got = self._harvest([_job("JOEY Restaurants", "Line Cook")],
                            {"joey-restaurants": (12, "Joey Restaurants")})
        self.assertEqual(got, {"joey-restaurants"})

    def test_a_live_board_stating_someone_else_is_rejected(self):
        # The us-bancorp failure in miniature: 200, populated, and not this employer.
        got = self._harvest([_job("Acme Robotics", "Cryostat Technician")],
                            {"acme-robotics": (300, "Acme Financial Group")})
        self.assertEqual(got, set())

    def test_a_board_that_states_no_name_is_not_evidence(self):
        """ens-solutions-llc is real: a live board whose og:title is the generic
        "Current Openings". It is somebody's board; nothing says whose."""
        got = self._harvest([_job("ENS Solutions, LLC", "Analyst")],
                            {"ens-solutions-llc": (5, "")})
        self.assertEqual(got, set())

    def test_an_empty_board_is_not_written_and_costs_no_second_request(self):
        """Intetics owns its slug and has nothing posted. Identifying it correctly is
        not a reason to write a target with no roles behind it."""
        asked = []
        with mock.patch.object(mod, "directory_pages",
                               lambda *a, **k: iter([[_job("Intetics", "Dev")]])), \
                mock.patch.object(mod, "workable_board", lambda t, **k: (0, set())), \
                mock.patch.object(mod, "workable_org_name",
                                  lambda t, **k: asked.append(t) or "Intetics"):
            self.assertEqual(mod.harvest_workable("workable", SPEC), set())
        self.assertEqual(asked, [], "a board with no roles was asked for its name")

    def test_a_block_mid_harvest_keeps_what_was_already_proven(self):
        """A partial harvest is a smaller run, not a wrong one - and it must not be
        mistaken for a complete one that found nothing."""
        got = self._harvest(
            [_job("Acme Robotics", "Cryostat Technician"),
             _job("Beta Foods", "Brine Line Operator")],
            {"acme-robotics": (4, "Acme Robotics"),
             "beta-foods": (7, "Beta Foods")},
            throttle_after=1)
        self.assertEqual(got, {"acme-robotics"})

    def test_a_block_that_lifts_is_resumed_not_abandoned(self):
        """Reproduced live 2026-09-29: --pages 8 threw a real 429 partway through a
        79-employer batch and the run recorded ZERO boards proven for the whole slice,
        including employers that came before the block. A block that later clears has
        to pick back up where it left off, not discard the rest of the run."""
        calls = {"beta-foods": 0}

        def board(tenant, **kw):
            if tenant == "beta-foods":
                calls["beta-foods"] += 1
                if calls["beta-foods"] == 1:
                    raise mod.Throttled(tenant)
            return {"acme-robotics": (4, ""), "beta-foods": (7, "")}.get(
                tenant, (None, ""))[0], set()

        with mock.patch.object(
                mod, "directory_pages",
                lambda *a, **k: iter([[_job("Acme Robotics", "Cryostat Technician"),
                                        _job("Beta Foods", "Brine Line Operator")]])), \
                mock.patch.object(mod, "workable_board", board), \
                mock.patch.object(
                    mod, "workable_org_name",
                    lambda t, **k: {"acme-robotics": "Acme Robotics",
                                     "beta-foods": "Beta Foods"}.get(t, "")):
            got = mod.harvest_workable("workable", SPEC)
        self.assertEqual(got, {"acme-robotics", "beta-foods"},
                          "beta-foods was dropped instead of retried after the block lifted")
        self.assertEqual(len(self.slept), 1, "one block should cost one cooldown sleep")

    def test_a_block_slows_the_sustained_pace_for_the_rest_of_the_run(self):
        """Multiplicative, not a guessed constant: the pace that got blocked is not
        trusted again for the rest of this run."""
        before = mod._PACE["gap"]
        self._harvest([_job("Acme Robotics", "Cryostat Technician"),
                       _job("Beta Foods", "Brine Line Operator")],
                      {"acme-robotics": (4, "Acme Robotics"),
                       "beta-foods": (7, "Beta Foods")},
                      throttle_after=1)
        self.assertGreater(mod._PACE["gap"], before)

    def test_giving_up_after_the_cooldown_ceiling_still_names_the_block(self):
        """A block that never lifts inside this process must still exit cleanly with
        whatever was proven, same as before - just after real cooldowns, not one."""
        got = self._harvest(
            [_job("Acme Robotics", "Cryostat Technician"),
             _job("Beta Foods", "Brine Line Operator")],
            {"acme-robotics": (4, "Acme Robotics"), "beta-foods": (7, "Beta Foods")},
            throttle_after=1)
        self.assertEqual(got, {"acme-robotics"})
        self.assertEqual(len(self.slept), mod._MAX_WORKABLE_COOLDOWNS,
                          "should cool down exactly the bounded number of times, not "
                          "loop forever and not give up on the first block")

    def test_the_bare_first_word_is_never_tried(self):
        """`galaxy_eye` -> greenhouse `galaxy` -> Galaxy Digital. The candidate list this
        borrows from already refuses it; pinned here because a local candidate loop
        written later would not."""
        self._harvest([_job("Galaxy Eye", "Radar Payload Lead")], {})
        self.assertNotIn("galaxy", self.probed)


class TestTheNameComesOffTheBoardAndIsNeverInvented(unittest.TestCase):
    """Measured against the real pages: og:title on apply.workable.com/<slug>/ is the
    employer's own name, and a board with no name of its own says "Current Openings"."""

    def _name(self, html):
        class _R:
            def read(self, n=None): return html.encode()
            def __enter__(self): return self
            def __exit__(self, *a): return False
        with mock.patch.object(mod.urllib.request, "urlopen", lambda *a, **k: _R()), \
                mock.patch.object(mod, "_pace", lambda: None):
            return mod.workable_org_name("serenity-mental-health-centers")

    def test_the_og_title_is_the_employers_name(self):
        self.assertEqual(
            self._name('<meta property="og:title" content="Serenity Mental Health '
                       'Centers"><title>Serenity - Current Openings</title>'),
            "Serenity Mental Health Centers")

    def test_the_generic_placeholder_is_no_name_at_all(self):
        self.assertEqual(
            self._name('<meta property="og:title" content="Current Openings">'), "")

    def test_a_page_that_will_not_load_states_nothing_rather_than_guessing(self):
        with mock.patch.object(mod.urllib.request, "urlopen",
                               mock.Mock(side_effect=OSError("reset"))), \
                mock.patch.object(mod, "_pace", lambda: None):
            self.assertEqual(mod.workable_org_name("acme-robotics"), "")

    def test_a_429_on_the_name_is_a_block_not_an_anonymous_board(self):
        """Read as "" it would reject a real employer for being asked at the wrong
        moment, and the run would say the board named nobody."""
        def blocked(req, timeout=None):
            raise urllib.error.HTTPError(req.full_url, 429, "Too Many", {}, None)
        with mock.patch.object(mod.urllib.request, "urlopen", blocked), \
                mock.patch.object(mod, "_pace", lambda: None):
            with self.assertRaises(mod.Throttled):
                mod.workable_org_name("acme-robotics")

    def test_a_404_on_the_name_is_simply_no_name(self):
        def missing(req, timeout=None):
            raise urllib.error.HTTPError(req.full_url, 404, "Not Found", {}, None)
        with mock.patch.object(mod.urllib.request, "urlopen", missing), \
                mock.patch.object(mod, "_pace", lambda: None):
            self.assertEqual(mod.workable_org_name("acme-robotics"), "")

    def test_the_name_request_is_paced_like_every_other(self):
        """Same host as the board probe, same Cloudflare block behind it."""
        with mock.patch.object(mod.urllib.request, "urlopen",
                               mock.Mock(side_effect=OSError("x"))), \
                mock.patch.object(mod, "_pace", mock.Mock()) as paced:
            mod.workable_org_name("acme-robotics")
        paced.assert_called_once()


class TestASliceIsASmallerPassAndNotAWeakerOne(unittest.TestCase):
    """The directory endpoint 429s around page 150 of ~8,400 and stays blocked, so every
    run reads a slice whether it asked for one or not. That is only survivable because
    the proof is a name the board states about itself: the same fact whether the run read
    twenty employers or twenty thousand. The proof this replaced -- a job title no OTHER
    employer used -- could only ever mean "no other among the ones we read", so a shorter
    read accepted MORE boards on weaker evidence.
    """

    def _harvest(self, batches, boards, pages):
        self.probed = []

        def board(tenant, **kw):
            self.probed.append(tenant)
            return boards.get(tenant, (None, ""))[0], set()

        with mock.patch.object(mod, "directory_pages",
                               lambda url, n, **k: iter(batches[:n] if n else batches)),                 mock.patch.object(mod, "workable_board", board),                 mock.patch.object(mod, "workable_org_name",
                                  lambda t, **k: boards.get(t, (None, ""))[1]):
            return mod.harvest_workable("workable", SPEC, pages)

    def test_the_same_board_is_accepted_whether_the_read_was_long_or_short(self):
        batches = [[_job("Acme Robotics", "Software Engineer")],
                   [_job("Beta Foods", "Software Engineer")]]
        boards = {"acme-robotics": (9, "Acme Robotics"),
                  "beta-foods": (9, "Beta Foods")}
        self.assertEqual(self._harvest(batches, boards, pages=1), {"acme-robotics"})
        self.assertEqual(self._harvest(batches, boards, pages=0),
                         {"acme-robotics", "beta-foods"})

    def test_a_shared_job_title_neither_proves_nor_disproves_anything_now(self):
        """Both employers post "Software Engineer" and both are still resolved, because
        the titles were never the evidence. Pinned so a revival of title matching has to
        argue with a test rather than slip back in."""
        got = self._harvest([[_job("Acme Robotics", "Software Engineer"),
                              _job("Beta Foods", "Software Engineer")]],
                            {"acme-robotics": (9, "Acme Robotics"),
                             "beta-foods": (9, "Beta Foods")}, pages=0)
        self.assertEqual(got, {"acme-robotics", "beta-foods"})

    def test_a_shorter_read_means_fewer_employers_probed_not_laxer_ones(self):
        batches = [[_job("Acme Robotics", "Cryostat Technician")],
                   [_job("Zeta Mining", "Shotfirer")]]
        self._harvest(batches, {}, pages=1)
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
            out = Path(d) / "emit.json"
            argv = ["discover_ats_tenants.py", "--vendor", "workable", "--emit", str(out)]
            # The generic pair is stubbed too, so a run that falls back to it writes a
            # target with the wrong name instead of hitting the network or raising -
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
            written = json.loads(out.read_text(encoding="utf-8"))
            self.assertEqual(json.loads(path.read_text(encoding="utf-8")), [])   # targets.json untouched

        self.assertEqual(len(written), 1)
        t = written[0]
        self.assertEqual(t["name"], "Acme Robotics")
        self.assertEqual(t["scrape_method"], "workable_api")
        # The URL WorkableScraper parses its slug out of, and the page a human applies on.
        self.assertEqual(t["scrape_url"],
                         "https://apply.workable.com/api/v3/accounts/acme-robotics/jobs")
        self.assertEqual(t["careers_url"], "https://apply.workable.com/acme-robotics/")


class TestABlockedPassDoesNotLookLikeAnUpToDatePass(unittest.TestCase):
    """Measured 2026-09-22: a --apply run 429'd on the *first* directory page, read no
    employers, and still printed "written: 14737 targets (+0)", took a backup and exited
    0 - identical, from the outside, to a run that found nothing new."""

    def _run(self, harvest_fn):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "targets.json"
            path.write_text(json.dumps([{
                "id": "already-here",
                "scrape_url": SPEC["board"].format(tenant="already-here"),
            }]), encoding="utf-8")
            argv = ["discover_ats_tenants.py", "--vendor", "workable", "--apply"]
            with mock.patch.object(mod, "TARGETS_FILE", path), \
                    mock.patch.object(mod, "harvest_workable", harvest_fn), \
                    mock.patch.object(mod, "verify_workable",
                                      lambda spec, t: ("ok", (t, "Acme Robotics", 4))), \
                    mock.patch.object(sys, "argv", argv):
                rc = mod.main()
            return rc, sorted(p.name for p in Path(d).iterdir())

    def test_a_directory_that_read_nothing_is_a_failure_not_a_clean_run(self):
        rc, files = self._run(lambda *a, **k: set())
        self.assertEqual(rc, 1)
        self.assertEqual(files, ["targets.json"], "a blocked run left a backup behind")

    def test_a_pass_that_finds_nothing_new_succeeds_and_writes_nothing(self):
        """Every candidate already configured is a real, healthy outcome - and still not
        worth a backup of a file about to be rewritten byte for byte."""
        rc, files = self._run(lambda *a, **k: {"already-here"})
        self.assertEqual(rc, 0)
        self.assertEqual(files, ["targets.json"])

    def test_a_pass_that_adds_something_succeeds(self):
        rc, _ = self._run(lambda *a, **k: {"acme-robotics"})
        self.assertEqual(rc, 0)


if __name__ == "__main__":
    unittest.main()
