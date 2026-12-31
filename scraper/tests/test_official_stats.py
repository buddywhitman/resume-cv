"""Official vacancy figures: what each parser takes from an office's file. Small samples in the shape each office sends; no network."""
import io
import json
import os
import sys
import unittest
import zipfile
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import official_stats as o  # noqa: E402

BLS = ("series_id                     \tyear\tperiod\t       value\tfootnote_codes\r\n"
       "JTS000000000000000JOL         \t2022\tM12\t       11234\t\r\n"
       "JTS000000000000000JOL         \t2026\tM09\t        7525\t\r\n"
       "JTS000000000000000JOL         \t2026\tM10\t        7739\tP\r\n"
       "JTS000000000000000JOL         \t2025\tM13\t        7400\t\r\n"       # a year's average
       "JTS000000000000000JOR         \t2026\tM10\t         4.6\tP\r\n"       # a rate
       "JTS000000NE0000000JOL         \t2026\tM10\t        1200\tP\r\n").encode()    # a region
CA = """"REF_DATE","GEO","Statistics","UOM","SCALAR_FACTOR","VECTOR","VALUE","STATUS"
"2026-09","Canada","Job vacancies","Number","units","v1481212145","511000","A"
"2026-10","Canada","Job vacancies","Number","units","v1481212145","515310","E"
"2026-11","Canada","Job vacancies","Number","units","v1481212145","",".."
"2026-10","Canada","Job vacancy rate","Percent","units","v1481212147","2.8","A"
"2026-10","Ontario","Job vacancies","Number","units","v1","190000","A"
"""


def zipped(text):
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("14100432_MetaData.csv", "x")
        z.writestr("14100432.csv", "\ufeff" + text)
    return b.getvalue()


def eurostat(**kw):
    d = {"id": ["freq", "nace_r2_1", "sizeclas", "s_adj", "indic_em", "geo", "time"], "size": [1, 1, 1, 1, 1, 3, 2],
         "dimension": {"geo": {"category": {"index": {"EU27_2020": 0, "DE": 1, "EL": 2}}}, "time": {"category": {"index": {"2026-Q2": 0, "2026-Q3": 1}}}},
         "value": {"0": 1, "1": 2, "2": 960000, "3": 945041, "4": 41000}, "status": {"3": "p", "5": "c"}}
    d.update(kw)
    return json.dumps(d).encode()


class Parsers(unittest.TestCase):
    def test_us_takes_the_national_level_in_vacancies(self):
        r = o.parse_bls(BLS, 2023)
        self.assertEqual([(x["region"], x["period"], x["value"], x["flag"]) for x in r],
                         [("country:us", "2026-09", 7525000.0, None), ("country:us", "2026-10", 7739000.0, "provisional")])

    def test_canada_skips_empty_months_rates_and_provinces(self):
        r = o.parse_statcan(zipped(CA), 2023)
        self.assertEqual([(x["period"], x["value"], x["flag"]) for x in r], [("2026-09", 511000.0, None), ("2026-10", 515310.0, "use with caution")])

    def test_canada_in_another_unit_is_refused(self):
        with self.assertRaises(ValueError):
            o.parse_statcan(zipped(CA.replace('"Number","units"', '"Number","thousands"')), 2023)

    def test_eurostat_uses_our_country_codes_and_drops_the_union_and_the_missing(self):
        r = o.parse_eurostat(eurostat(), 2023)
        self.assertEqual([(x["region"], x["period"], x["value"], x["flag"]) for x in r],
                         [("country:de", "2026-Q2", 960000.0, None), ("country:de", "2026-Q3", 945041.0, "provisional"), ("country:gr", "2026-Q2", 41000.0, None)])

    def test_eurostat_with_two_industries_in_the_answer_is_refused(self):
        with self.assertRaises(ValueError):
            o.parse_eurostat(eurostat(size=[1, 2, 1, 1, 1, 3, 2]), 2023)

    def test_every_country_is_one_we_have(self):
        import taxonomy
        codes = set(taxonomy.SCOPE_TO_COUNTRY)
        for g in ("AT BE BG CH CY CZ DE DK EE EL ES FI FR HR HU IE IS IT LT LU LV MK MT NL NO PL PT RO SE SI SK TR").split():
            self.assertIn(o.EUROSTAT_SCOPE.get(g, g.lower()), codes, g)
        self.assertTrue({"us", "ca"} <= codes)


class ByHand(unittest.TestCase):
    HEAD = ",".join(o.COLS) + "\n"

    def test_a_survey_figure_needs_its_error(self):
        line = "plfs_annual,workers,state:in-ka,2026,51.2,{},,percent,https://www.mospi.gov.in/x\n"
        with self.assertRaisesRegex(ValueError, "standard error"):
            o.parse_file(self.HEAD + line.format(""))
        self.assertEqual(o.parse_file(self.HEAD + line.format("1.4"))[0]["rse"], 1.4)

    def test_a_figure_needs_its_link_and_a_period_we_can_read(self):
        for bad in ("s,x,country:india,2026-10,5,,,vacancies,\n", "s,x,country:india,Oct 2026,5,,,vacancies,https://x.in\n", "s,x,india,2026-10,5,,,vacancies,https://x.in\n"):
            with self.assertRaises(ValueError):
                o.parse_file(self.HEAD + bad)


class Reading(unittest.TestCase):
    def test_robots_is_asked_before_the_file(self):
        with mock.patch.object(o.crawl_policy, "check_sync", side_effect=o.crawl_policy.RobotsDisallowed("no")), \
                mock.patch.object(o.urllib.request, "urlopen") as net:
            with self.assertRaises(o.crawl_policy.RobotsDisallowed):
                o._read(o.BLS_FILE)
        net.assert_not_called()

    def test_one_office_down_does_not_stop_the_others_and_is_reported(self):
        def read(url):
            if "bls" in url:
                raise OSError("timed out")
            return zipped(CA) if "statcan" in url else eurostat()
        with mock.patch.object(o, "_read", read), self.assertLogs("official_stats", "INFO") as log:
            self.assertEqual(o.main([]), 1)
        text = "\n".join(log.output)
        self.assertIn("bls_jolts: not read", text)
        self.assertIn("statcan_jvws: ", text)
        self.assertIn("eurostat_jvs: 3 figures", text)

    def test_every_source_says_what_it_counts_and_whom_to_credit(self):
        self.assertEqual(set(o.READERS), set(o.SOURCES))
        for s in o.SOURCES.values():
            self.assertTrue(s["counts"] and s["credit"] and s["name"])


if __name__ == "__main__":
    unittest.main()
