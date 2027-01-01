"""The listed-issuer registry: unique symbols, reviewed identifications, no guessed merges.

company_entities.ticker is what every ticker view groups on, so two issuers sharing one
string would put one company's hiring on another's position. HAL is Halliburton and
Hindustan Aeronautics, BA is Boeing and BAE Systems, SAN is Santander and Sanofi.
"""
import json
import sys
import unittest
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))

import entities as E  # noqa: E402

KNOWN_EXCHANGES = set(E._SUFFIX) | E._BARE_EXCHANGES | {"PRIVATE"}


class TestSymbols(unittest.TestCase):
    def test_no_two_listings_share_a_symbol(self):
        by = defaultdict(set)
        for canon, (t, ex, _c, _p) in E.ENTITIES.items():
            if t:
                by[E.symbol(t, ex)].add((t, ex))
        self.assertEqual({s: v for s, v in by.items() if len(v) > 1}, {})

    def test_the_convention(self):
        self.assertEqual(E.symbol("HAL", "NSE"), "HAL")
        self.assertEqual(E.symbol("HAL", "NYSE"), "HAL.US")
        self.assertEqual(E.symbol("BA", "NYSE"), "BA")
        self.assertEqual(E.symbol("BA", "LSE"), "BA.L")
        self.assertEqual(E.symbol("SIE", "XETRA"), "SIE.DE")
        self.assertEqual(E.symbol("0700", "HKEX"), "0700.HK")
        self.assertEqual(E.symbol("005930", "KRX"), "005930.KS")
        self.assertIsNone(E.symbol(None, "PRIVATE"))

    def test_the_colliding_pairs_are_kept_apart(self):
        self.assertEqual(E.resolve("Halliburton")["ticker"], "HAL.US")
        self.assertEqual(E.resolve("Hindustan Aeronautics")["ticker"], "HAL")
        self.assertEqual(E.resolve("Boeing")["ticker"], "BA")
        self.assertEqual(E.resolve("BAE Systems")["ticker"], "BA.L")
        self.assertEqual(E.resolve("Santander")["ticker"], "SAN.MC")
        self.assertEqual(E.resolve("Sanofi")["ticker"], "SAN.PA")

    def test_a_typed_ticker_finds_its_listing_only_when_unambiguous(self):
        self.assertEqual(E.resolve_symbol("sie"), "SIE.DE")
        self.assertEqual(E.resolve_symbol("SIE.DE"), "SIE.DE")
        self.assertEqual(E.resolve_symbol("hal"), "HAL")
        self.assertEqual(E.resolve_symbol("brk"), "BRK.B")
        self.assertIsNone(E.resolve_symbol("san"), "Madrid and Paris: must not pick one")
        self.assertIsNone(E.resolve_symbol(""))

    def test_local_ticker_travels_with_the_symbol(self):
        r = E.resolve("Siemens")
        self.assertEqual((r["ticker"], r["local_ticker"], r["exchange"]),
                         ("SIE.DE", "SIE", "XETRA"))


class TestRegistryFile(unittest.TestCase):
    DOC = json.loads((ROOT / "data" / "listed_issuers.json").read_text(encoding="utf-8"))

    def test_it_loads(self):
        self.assertGreater(E.LISTED_LOADED, 500)

    def test_rows_are_complete_and_on_known_exchanges(self):
        for r in self.DOC["issuers"]:
            self.assertTrue(r["canonical"] and r["ticker"] and r["source"], r)
            self.assertIn(r["exchange"], KNOWN_EXCHANGES, r)
            if " [nse:" in r["canonical"]:   # exact-only row: reachable through r["exact"] only
                self.assertTrue(r["exact"], r)
                continue
            self.assertEqual(r["canonical"], E.normalize(r["canonical"]) or r["canonical"], r)

    def test_parents_and_aliases_point_at_known_issuers(self):
        missing = {p for (_t, _e, _c, p) in E.ENTITIES.values() if p and p not in E.ENTITIES}
        self.assertEqual(missing, set())
        self.assertEqual([a for a, c in E.ALIASES.items() if c not in E.ENTITIES], [])

    def test_a_rejection_never_disables_a_live_row(self):
        """A rejected key that is also a canonical or alias would silently switch off an
        identification somebody made on purpose."""
        self.assertGreater(len(E.REJECTED), 10)
        self.assertEqual(sorted(k for k in E.REJECTED if k in E.ENTITIES or k in E.ALIASES), [])

    def test_the_file_never_overrides_a_hand_written_row(self):
        # Code rows win; a file row with the same canonical is ignored, so it must not
        # exist at all (it would read as an identification nobody can see applied).
        src = (ROOT / "entities.py").read_text(encoding="utf-8")
        for r in self.DOC["issuers"]:
            self.assertNotIn(f'\n    "{r["canonical"]}": (', src, r["canonical"])

    def test_a_subsidiary_carries_its_parents_ticker(self):
        for canon, (t, ex, _c, parent) in E.ENTITIES.items():
            if parent and E.ENTITIES[parent][0] and t:
                pt, pex = E.ENTITIES[parent][:2]
                self.assertEqual(E.symbol(t, ex), E.symbol(pt, pex), canon)


class TestReviewedIdentifications(unittest.TestCase):
    """Each of these was decided by reading the employer's board, not by the name."""

    def test_identified(self):
        cases = {
            "Raytheon": "RTX", "Marsh & McLennan": "MRSH", "AccorHotel": "AC.PA",
            "The Home Depot": "HD", "Elsevier": "REL.L", "Gulfstream": "GD",
            "Marina Bay Sands": "LVS", "Sephora": "MC.PA", "Pure Storage": "P",
            "HDFC ERGO": "HDFCBANK", "Tencent": "0700.HK", "Prudential": "PRU.L",
            "Domino's": "DPZ", "Securitas": "SECU-B.ST", "Ericsson India": "ERIC-B.ST",
        }
        for name, sym in cases.items():
            self.assertEqual(E.resolve(name)["ticker"], sym, name)

    def test_name_alikes_stay_unresolved(self):
        """Exact normalised-name matches a reviewer rejected."""
        for name in ("Tata", "Air India", "SIG", "Brunswick Group", "Goodwin", "Fortis",
                     "Reliance", "Vinci", "StepStone Group", "NMDC", "Compass Technology Group",
                     "ASM International", "Zip"):
            self.assertIsNone(E.resolve(name)["ticker"], name)

    def test_a_subsidiary_names_its_parent(self):
        r = E.resolve("Raytheon")
        self.assertEqual((r["canonical"], r["parent"]), ("raytheon", "rtx"))
        self.assertEqual(E.resolve("Credit Karma")["parent"], "intuit")


class TestRefreshReachesInactiveCompanies(unittest.TestCase):
    """An employer with no live postings still has company_daily history; its row must be
    re-resolved too, or a symbol change leaves 'ASML' beside 'ASML.AS'."""

    def test_stale_rows_are_re_resolved(self):
        upserts = []

        class Cur:
            rowcount = 0

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def execute(self, sql, params=None):
                self.sql = sql
                if "INSERT INTO company_entities" in sql:
                    upserts.append(params)

            def fetchall(self):
                if "industry_domain" in self.sql:          # the role-mix read for sectors
                    return [("Siemens", "hardware_engineering", 12)]
                if "FROM jobs" in self.sql:
                    return [("Siemens", 12)]
                return [("ASML", 0)]

        class Conn:
            def cursor(self):
                return Cur()

            def commit(self):
                pass

        stats = E.refresh(Conn())
        self.assertEqual(stats["seen"], 2)
        by = {p[0]: p for p in upserts}
        self.assertEqual(by["ASML"][2], "ASML.AS")
        self.assertEqual(by["ASML"][8], 0)
        self.assertEqual(by["Siemens"][2], "SIE.DE")


class TestBasketsUseStoredSymbols(unittest.TestCase):
    def test_semiconductor_layers(self):
        import signals
        for layer, tickers in signals.SEMI_LAYERS.items():
            for t in tickers:
                self.assertIn(t, E.SYMBOLS, f"{layer}: {t}")

    def test_it_services_basket(self):
        import inspect
        import signals
        src = inspect.getsource(signals)
        start = src.index('tickers = ["TCS"')
        names = src[start:src.index("]", start)].split("[", 1)[1]
        for t in [x.strip().strip('"') for x in names.split(",") if x.strip()]:
            self.assertIn(t, E.SYMBOLS, t)


if __name__ == "__main__":
    unittest.main()


class GenericIndianNamesNeedEvidence(unittest.TestCase):
    """A generic word must never put a foreign employer's hiring on an Indian ticker
    (scripts/audits/ticker_registry/guard_generic.py, docs/india-listed-coverage.md)."""

    def test_bare_generic_names_do_not_map(self):
        for name in ("Avalon", "Titan", "Urban", "Birla", "Trent", "KSB", "ACC", "DLF"):
            r = E.resolve(name)
            self.assertNotEqual((r or {}).get("exchange"), "NSE", name)

    def test_real_issuers_map_by_their_distinctive_full_name(self):
        for name, sym in (("Avalon Technologies Limited", "AVALON"), ("Titan Company Limited", "TITAN"),
                          ("Urban Company", "URBANCO"), ("Trent Limited", "TRENT"), ("ACC Limited", "ACC")):
            r = E.resolve(name)
            self.assertEqual(((r or {}).get("ticker"), (r or {}).get("exchange")), (sym, "NSE"), name)

    def test_short_canonicals_are_exact_only(self):
        doc = json.loads((Path(E.__file__).parent / "data" / "listed_issuers.json").read_text(encoding="utf-8"))
        for r in doc["issuers"]:
            if r.get("exchange") in ("NSE", "BSE") and "[nse:" not in r["canonical"]:
                self.assertGreater(len(r["canonical"]), 3, r["canonical"])


class QuarantinedIndianMappings(unittest.TestCase):
    def test_quarantined_names_resolve_to_nothing(self):
        for name in ("Indian Oil Corporation", "Nykaa", "Alembic Pharmaceuticals", "SAIL", "Bhel"):
            self.assertIsNone(E.resolve(name).get("ticker"), name)

    def test_full_names_of_alias_only_quarantines_still_map(self):
        self.assertEqual(E.resolve("Steel Authority of India")["local_ticker"], "SAIL")
        self.assertEqual(E.resolve("Bharat Heavy Electricals")["local_ticker"], "BHEL")

    def test_verified_boards_keep_their_mapping(self):
        for name, sym in (("Wipro", "WIPRO"), ("Tata Capital", "TATACAP"), ("LTIMindtree", "LTM")):
            self.assertEqual(E.resolve(name)["local_ticker"], sym, name)

    def test_quarantine_and_verified_never_overlap(self):
        doc = json.loads((ROOT / "data" / "listed_issuers.json").read_text(encoding="utf-8"))
        self.assertFalse(set(doc["quarantine"]) & set(doc["verified_boards"]))
