"""Titles in ten other languages find their field (title_words.py), and a word of theirs is never
read as an English skill, a guard's job or another country."""
import json
import os
import unittest
from contextlib import redirect_stdout
from io import StringIO
from unittest import mock

os.environ.setdefault("SKIP_DB_POOL", "true")

import retag_jobs  # noqa: E402
import taxonomy  # noqa: E402
import title_words  # noqa: E402
from hierarchical_tagger import extract_skills  # noqa: E402
from sector_adapters import classify_market_location_scope, location_scopes  # noqa: E402

# Real titles from our own country pages, 1 January 2027.
TITLES = {
    "Mitarbeiter Küche in Teilzeit (m/w/d)": "hospitality/fnb/cooks",
    "Verkäufer/in (a) 60% in der Filiale Heimberg": "hospitality/retail_ops",
    "Springer Objektschutz (m/w/d) - Raum Klagenfurt": "trades/security_services",
    "Lernende Detailhandelsfachfrau/-mann EFZ (a) in der Filiale Cham": "hospitality/retail_ops",
    "Técnico Hvac Especialista (Minas Gerais)": "trades",
    "Arrumadeira (o)": "hospitality/hotel_ops/hotel_housekeeping",
    "OPERADOR PA CARREGADEIRA (FERTILIZANTES)": "trades/construction/equipment_ops",
    "Ayudante de habitaciones": "hospitality/hotel_ops/hotel_housekeeping",
    "VENDEDOR/A - 30h - Sant Joan d'Alacant": "hospitality/retail_ops",
    "Commis de Salle (H/F) - Bistrot La Canourgue - CDI": "hospitality/fnb/servers",
    "Technicien systèmes et réseaux H/F": "engineering/it_support",
    "Assistant(e) dentaire référent(e)": "healthcare/allied_health/dental_team",
    "Addetto/a alle vendite": "hospitality/retail_ops",
    "Beveiliger IJmuiden": "trades/security_services",
    "Sælger til JYSK Hørsholm": "business/sales",
    "Arbejdsleder til lager": "operations/supply_chain/warehouse",
    "Skykonsulent": "engineering/infra/cloud",
    "Skiftchef härvtillverkning – ABB Machines": "operations/manufacturing",
    "Operator ładowarki/ Operator żurawia samojezdnego ( M/K)": "trades/construction/equipment_ops",
    "Specjalista ds. Handlu Detalicznego i Franczyzy (K/M)": "hospitality/retail_ops",
    "Pracownik Ochrony Galerii Handlowej": "trades/security_services/guards",
}


class TestTitles(unittest.TestCase):
    def test_each_title_lands_in_its_field(self):
        for title, want in TITLES.items():
            got = taxonomy.classify_category(title)
            self.assertTrue(got == want or got.startswith(want + "/"), f"{title!r}: {got!r}, wanted {want!r}")

    def test_every_path_in_the_tables_exists(self):
        for table in (title_words.FIRST, title_words.LATER):
            self.assertEqual([p for p in table if p not in taxonomy.CATEGORY_INDEX], [])

    def test_an_english_title_keeps_its_field(self):
        for title, want in {"Assurance Manager": "", "Store Manager": "hospitality/retail_ops/store_mgmt",
                            "OT Security Officer": "engineering/security",
                            "Security Officer": "trades/security_services/guards",
                            "Supply Network Frontend Engineer": "engineering/software/frontend",
                            "Commis Chef": "hospitality/fnb/chefs"}.items():
            got = taxonomy.classify_category(title)
            self.assertTrue(got.startswith(want), f"{title!r}: {got!r}")


class TestDescriptions(unittest.TestCase):
    def test_a_privacy_notice_names_no_field(self):
        for text in ("Zapewniamy pełną ochronę. Administrator danych: zasady ochrony danych osobowych, ochrona zdrowia.",
                     "Vi behandler dine data i henhold til reglerne. Data slettes efter seks måneder."):
            self.assertEqual(taxonomy.classify_category("Specjalista", text), "")

    def test_a_description_that_names_the_work_still_decides(self):
        self.assertTrue(taxonomy.classify_category("Associate", "You will work as a security guard on site.")
                        .startswith("trades/security_services"))


class TestSkills(unittest.TestCase):
    def test_everyday_words_are_not_skills(self):
        for text in ("wir arbeiten mit dem team in der filiale", "twoim zadaniem jest obsługa klienta",
                     "vi söker en person med sen erfarenhet, sen ansökan", "restaurant rive gauche à paris",
                     "the national park service (nps) protects parks"):
            self.assertEqual(set(extract_skills(text)) & set(retag_jobs.FALSE_SKILLS), set(), text)

    def test_the_skill_itself_is_still_read(self):
        for text, want in {"unit tests with jest and cypress": "jest", "react, typescript, jest": "jest",
                           "sen teaching assistant": "special educational needs",
                           "pupils with special educational needs": "special educational needs",
                           "animations in rive or lottie": "rive", "own csat and nps": "net promoter score",
                           "build digital elevation models": "digital elevation models"}.items():
            self.assertIn(want, extract_skills(text), text)

    def test_stored_skills_lose_only_what_the_text_does_not_name(self):
        keep = retag_jobs.skills_without_false
        self.assertEqual(keep(["python", "jest", "digital elevation models"], "Programista",
                              "Python i React, testy: Jest. Praca z dem"), ["python", "jest"])
        # No text stored: a React job may well use Jest, a guard does not.
        self.assertEqual(keep(["react", "jest"], "Frontend Developer", None, "engineering/software/frontend"), ["react", "jest"])
        self.assertEqual(keep(["ms office", "jest"], "Pracownik ochrony", None, "trades/security_services"), ["ms office"])


class TestPlaces(unittest.TestCase):
    def test_new_mexico_is_not_mexico(self):
        for text, want in {"Dulce, New Mexico": "us", "New Mexico": "us", "Cuba, New Mexico": "us", "New England": "us",
                           "East Jordan, Michigan": "us", "US, New Mexico, Albuquerque": "us",
                           "Mexico City, Mexico": "mx", "Tijuana, Baja California, Mexico": "mx",
                           "Papua New Guinea": "pg", "Amman, Jordan": "jo", "Belfast, Northern Ireland": "uk",
                           "Benin-Stadt, Nigeria": "ng", "Cotonou, Benin": "bj"}.items():
            self.assertEqual(classify_market_location_scope(text), want, text)
            self.assertEqual(location_scopes(text), [want], text)


class _Cursor:
    """Answers the three queries the retag passes make and keeps what they write."""
    def __init__(self, db):
        self.db = db

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def execute(self, sql, args=None):
        self.rows = self.db.texts if "job_descriptions d ON" in sql and "j.id = ANY" in sql else self.db.rows

    def fetchall(self):
        return self.rows


class _Db:
    def __init__(self, rows, texts=()):
        self.rows, self.texts = rows, list(texts)

    def cursor(self, *a, **k):
        return _Cursor(self)

    def commit(self):
        pass


class TestStoredRows(unittest.TestCase):
    def _written(self, run):
        with mock.patch.object(retag_jobs.psycopg2.extras, "execute_batch") as batch, \
                mock.patch.object(retag_jobs.Path, "write_text") as undo, redirect_stdout(StringIO()):
            run()
        return [r for c in batch.call_args_list for r in c.args[2]], json.loads(undo.call_args.args[0]) if undo.called else []

    def test_a_misread_field_is_read_again(self):
        rows = [(1, "Specjalista", "trades/security_services"), (2, "Associate", "trades/security_services"),
                (3, "Specjalista", "trades/security_services"), (4, "Arbejdsleder til lager", "data_ai/data")]
        texts = [(1, "Zasady ochrony danych osobowych."), (2, "Work as a security guard.")]
        wrote, undo = self._written(lambda: retag_jobs.categories(_Db(rows, texts), True, recategorize=True))
        got = {jid: path for path, jid in wrote}
        self.assertIsNone(got[1])                       # the text names no field
        self.assertNotIn(3, got)                        # no text stored: left alone
        self.assertEqual(got[4], "operations/supply_chain/warehouse")
        self.assertTrue(got.get(2, "trades/security_services").startswith("trades/security_services"))
        self.assertIn([1, "trades/security_services"], undo)

    def test_misread_places_are_corrected(self):
        rows = [(1, "Dulce, New Mexico", "mx", ["mx"]), (2, "US, New Mexico", "us", ["us"])]
        wrote, _ = self._written(lambda: retag_jobs.locations(_Db(rows), True, misread_only=True))
        self.assertEqual(wrote, [("us", ["us"], 1)])

        rows = [(1, "CA - Livermore", "ca", ["ca"]), (2, "CA - Toronto", "ca", ["ca"]), (3, "IL - Chicago - Glencoe", "il", ["il"])]
        wrote, _ = self._written(lambda: retag_jobs.locations(_Db(rows), True, misread_only=True))
        self.assertEqual(wrote, [("us", ["us"], 1), ("us", ["us"], 3)])

    def test_an_age_stored_as_experience_is_read_again(self):
        rows = [(1, "Security Officer", None, "senior", 21, []), (2, "Plant Engineer", None, "senior", 12, []),
                (3, "Delivery Driver", "Must be at least 21 years of age. 2 years of driving experience required.", "senior", 21, ["visa"])]
        db = _Db(rows)
        with mock.patch.object(_Cursor, "__iter__", lambda c: iter(c.rows), create=True):
            wrote, undo = self._written(lambda: retag_jobs.years_pass(db, True))
        self.assertEqual([(w[-1], w[1]) for w in wrote], [(1, 2), (3, 2)])
        self.assertNotIn("senior", [w[0] for w in wrote])
        self.assertEqual(wrote[1][2], ["visa"])
        self.assertEqual([(u["id"], u["yoe_min"]) for u in undo], [(1, 21), (3, 21)])


if __name__ == "__main__":
    unittest.main()
