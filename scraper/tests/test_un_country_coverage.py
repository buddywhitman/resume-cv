"""Who is allowed to tell us where they can work.

The work-authorisation step offered 45 countries while the location classifier could
already file a posting under 105. The two were never compared, so the gap sat there: 28
countries had live roles in the index that no user could claim the right to work in, and
the feed's own eligibility filter is the thing that hid them. Measured on the live index
at the time this was written, 337 active rows - Romania 35, Armenia 17, Hungary 11,
Ukraine 10, Costa Rica 10, Slovakia 10, Egypt 9, Greece 8, Turkiye 7, Serbia 7,
Luxembourg 6, Czechia 5, Qatar 4, Lithuania 4, Bulgaria 4, Kuwait 3, Morocco 3, Peru 3,
Cyprus 2, Malta 1, Croatia 1, Latvia 1, Estonia 1, Kazakhstan 1, Moldova 1 - were
reachable only by someone who had switched every eligibility filter off.

Two invariants, and the first is the one that matters:

  * Anything the classifier can emit must be claimable. This is the coupling that broke,
    and it breaks silently: adding a country to COUNTRY_ALIASES is a one-line change that
    starts producing rows nobody can see. It caught the `"laos": "la country"` typo in
    sector_adapters.py, a market code with a space in it that no card or SQL filter could
    ever have matched.
  * Every UN member state is offered, because "any geography" in the mission is either
    true or it is marketing. The list below is spelled out rather than derived from a
    package: it is a fact about the world that changes about once a decade, and a
    dependency that can resolve differently between the runner and the edge node is a
    worse way to store it than 193 literals somebody can read.

Non-UN entries are deliberate and allowed - Taiwan, Hong Kong, Macau and Puerto Rico
employ people and the classifier already emits all four.
"""
import unittest

import sector_adapters
import taxonomy

# ISO 3166-1 alpha-2 for the 193 UN member states.
UN_MEMBERS = frozenset("""
ad ae af ag al am ao ar at au az ba bb bd be bf bg bh bi bj bn bo br bs bt bw by bz
ca cd cf cg ch ci cl cm cn co cr cu cv cy cz de dj dk dm do dz ec ee eg er es et fi
fj fm fr ga gb gd ge gh gm gn gq gr gt gw gy hn hr ht hu id ie il in iq ir is it jm
jo jp ke kg kh ki km kn kp kr kw kz la lb lc li lk lr ls lt lu lv ly ma mc md me mg
mh mk ml mm mn mr mt mu mv mw mx my mz na ne ng ni nl no np nr nz om pa pe pg ph pk
pl pt pw py qa ro rs ru rw sa sb sc sd se sg si sk sl sm sn so sr ss st sv sy sz td
tg th tj tl tm tn to tr tt tv tw tz ua ug us uy uz vc ve vn vu ws ye za zm zw
""".split()) - {"tw"} | {"gb"}   # Taiwan is not a member; the UK's code is gb.

# The picker calls the United Kingdom "uk" and India "india" downstream. Neither is the
# ISO code, and both predate this test by a long way, so map rather than churn them.
PICKER_ALIAS = {"uk": "gb"}

# Markets that are not UN member states but do employ people, and that the location
# classifier already produces. Present on purpose; listed so a fifth one cannot be added
# without someone deciding to.
NON_MEMBERS = frozenset({"tw", "hk", "mo", "pr"})

# Scope values that are real answers but are not a country. `multiple` is the largest of
# the three on the live index (600 rows): "EMEA", "3 Locations", a posting that spans
# markets. None of them belong on a country card.
NOT_A_COUNTRY = frozenset({"remote", "unspecified", "multiple"})


def picker_codes():
    return [c["code"] for r in taxonomy.REGIONS for c in r["countries"]]


class TestEveryClassifiedCountryIsClaimable(unittest.TestCase):
    """The coupling that actually broke."""

    def test_no_market_code_exists_that_no_user_can_claim(self):
        emitted = ((set(sector_adapters.COUNTRY_ALIASES.values())
                    | set(sector_adapters.UNAMBIGUOUS_CITIES.values()))
                   - NOT_A_COUNTRY)
        claimable = set(taxonomy.COUNTRY_TO_SCOPE.values())
        orphans = sorted(emitted - claimable)
        self.assertEqual([], orphans,
                         "the classifier files jobs under market codes the work-auth "
                         "picker cannot claim, so those rows are invisible to anyone "
                         "with eligibility filters on: " + ", ".join(orphans))

    def test_no_market_code_has_a_space_in_it(self):
        """`"laos": "la country"` - the disambiguating suffix that belongs on a key,
        pasted onto the value. It reaches the database as location_scope and nothing
        downstream can match it."""
        bad = sorted(v for v in sector_adapters.COUNTRY_ALIASES.values() if " " in v)
        self.assertEqual([], bad, "market codes are ISO-ish tokens, not phrases: %r" % bad)

    def test_every_offered_country_is_a_scope_the_index_could_hold(self):
        """The other direction: a card that can only ever return zero is a dead end the
        user has to discover by clicking it."""
        for code in picker_codes():
            self.assertIn(code, taxonomy.COUNTRY_TO_SCOPE,
                          "%s is offered but has no market scope" % code)


class TestEveryUnMemberStateIsOffered(unittest.TestCase):
    def test_all_193_are_present(self):
        have = {PICKER_ALIAS.get(c, c) for c in picker_codes()}
        missing = sorted(UN_MEMBERS - have)
        self.assertEqual([], missing,
                         "UN member states a job seeker cannot select: " + ", ".join(missing))

    def test_nothing_is_offered_that_is_neither_a_member_nor_a_known_exception(self):
        have = {PICKER_ALIAS.get(c, c) for c in picker_codes()}
        extra = sorted(have - UN_MEMBERS - NON_MEMBERS)
        self.assertEqual([], extra,
                         "offered, but neither a UN member nor a listed exception: "
                         + ", ".join(extra))


class TestTheTableIsWellFormed(unittest.TestCase):
    def test_codes_are_unique(self):
        codes = picker_codes()
        dupes = sorted({c for c in codes if codes.count(c) > 1})
        self.assertEqual([], dupes, "a country listed in two regions: %r" % dupes)

    def test_codes_are_two_letters(self):
        self.assertEqual([], [c for c in picker_codes() if len(c) != 2 or not c.isalpha()])

    def test_every_country_has_a_name_and_at_least_one_status(self):
        for r in taxonomy.REGIONS:
            for c in r["countries"]:
                self.assertTrue(c["name"].strip(), c["code"])
                self.assertTrue(c["visas"], "%s offers no way to say you can work there"
                                            % c["code"])

    def test_every_status_has_a_label(self):
        """An unlabelled key renders as the raw token - "highly_skilled_migrant" in a
        list of prose options."""
        for r in taxonomy.REGIONS:
            for c in r["countries"]:
                for v in c["visas"]:
                    self.assertIn(v, taxonomy.VISA_LABEL,
                                  "%s offers %r, which has no label" % (c["code"], v))

    def test_region_ids_are_stable(self):
        """Region ids are navigation-only in the cascade and are never written to a
        profile, but they ARE what the UI opens by, and the three added here are the
        reason Africa is no longer four countries on the end of the Middle East."""
        ids = [r["id"] for r in taxonomy.REGIONS]
        self.assertEqual(len(ids), len(set(ids)))
        for expected in ("south_asia", "north_america", "europe_west", "europe_nordic",
                         "europe_east", "middle_east", "central_asia", "africa",
                         "asia_pacific", "latam"):
            self.assertIn(expected, ids)

    def test_india_still_maps_to_its_own_scope(self):
        """The one country whose card key and market code differ; the index stores
        'india', not 'in'."""
        self.assertEqual("india", taxonomy.COUNTRY_TO_SCOPE["in"])
        self.assertEqual("in", taxonomy.SCOPE_TO_COUNTRY["india"])


class TestTheFeedSurvivesTheBiggerTable(unittest.TestCase):
    """Two things broke the moment the picker went from 45 countries to 197."""

    def test_every_country_has_a_label_that_is_not_its_own_code(self):
        """LOCATION_SCOPE_LABEL used to be a second hand-typed country list, and its
        fallback is `scope.upper()` - so a newly-offered country's filter chip read "RO"."""
        import dashboard
        for code, name in taxonomy.COUNTRY_NAME.items():
            scope = taxonomy.COUNTRY_TO_SCOPE[code]
            label = dashboard.LOCATION_SCOPE_LABEL.get(scope, scope.upper())
            self.assertNotEqual(label, scope.upper(),
                                "%s (%s) would render as a bare code" % (name, scope))

    def test_the_feed_offers_live_countries_not_the_whole_table(self):
        """197 chips, nearly all matching zero rows, is the dead end the City chips were.
        The Location group offers only the countries the profile names (the server's
        place_options, else myCityScopes), never the whole country table."""
        import os
        here = os.path.dirname(os.path.abspath(__file__))
        tpl = open(os.path.join(here, "..", "dashboard_template.html"),
                   encoding="utf-8").read()
        body = tpl[tpl.index("function placeOptionList(){"):]
        body = body[:body.index("\n}\n")]
        self.assertIn("state.placeOptions", body)
        self.assertIn("myCityScopes()", body)
        self.assertNotIn("TAX.regions", body,
                         "the Location filter must not fall back to every country on earth")

    def test_the_browser_never_refilters_by_country(self):
        """/api/domains can offer "eu", which is not any row's own scope, and the server may
        loosen a country that matched too little. SQL is the only place a country filters:
        a second in-browser pass over loc_scope emptied feeds both ways."""
        import os
        here = os.path.dirname(os.path.abspath(__file__))
        tpl = open(os.path.join(here, "..", "dashboard_template.html"),
                   encoding="utf-8").read()
        body = tpl[tpl.index("function visible(){"):]
        body = body[:body.index("\n}\n")]
        self.assertNotIn("loc_scope", body)
        self.assertNotIn("f.places", body)


if __name__ == "__main__":
    unittest.main(verbosity=2)
