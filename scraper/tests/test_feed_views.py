"""Feed views (table, cards, map, swipe) and the map's geocoding (geo.py).

The map places a role only where its location names a city that means one place in the role's
own country. A wrong pin is worse than no pin, so most of these pin the cases that must stay
OFF the map.
"""
import os
import unittest

os.environ.setdefault("SKIP_DB_POOL", "1")

import geo  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
TPL = open(os.path.join(HERE, "..", "dashboard_template.html"), encoding="utf-8").read()
DASH = open(os.path.join(HERE, "..", "dashboard.py"), encoding="utf-8").read()


def near(pt, lat, lng, tol=0.6):
    return pt is not None and abs(pt[0] - lat) < tol and abs(pt[1] - lng) < tol


class TestGeo(unittest.TestCase):
    def test_places_common_city_strings(self):
        self.assertTrue(near(geo.job_geo("New York, New York, USA", "us"), 40.71, -74.0))
        self.assertTrue(near(geo.job_geo("London, London, United Kingdom", "uk"), 51.5, -0.13))
        self.assertTrue(near(geo.job_geo("Bangalore, India", "india"), 12.97, 77.59))
        self.assertTrue(near(geo.job_geo("Paris, France", "fr"), 48.85, 2.35))
        self.assertTrue(near(geo.job_geo("Dallas, Texas, USA", "us"), 32.78, -96.8))

    def test_a_named_us_state_decides_the_city(self):
        # Pasadena, Maryland - never Pasadena, Texas or California.
        self.assertTrue(near(geo.job_geo("2582 - PASADENA, MD", "us"), 39.1, -76.57))
        self.assertTrue(near(geo.job_geo("Pasadena, CA", "us"), 34.15, -118.14))
        self.assertTrue(near(geo.job_geo("Portland, OR", "us"), 45.52, -122.68))
        self.assertTrue(near(geo.job_geo("Portland, ME", "us"), 43.66, -70.26))
        self.assertTrue(near(geo.job_geo("Paris, TX", "us"), 33.66, -95.56))

    def test_ambiguous_or_placeless_locations_stay_off_the_map(self):
        for loc, scope in [("Pasadena", "us"), ("Portland", "us"), ("Springfield", "us"),
                           ("Paris", "us"), ("Remote", "remote"), ("3 Locations", "multiple"),
                           ("", "us"), (None, "us"), ("Telangana, South, India", "india")]:
            self.assertIsNone(geo.job_geo(loc, scope), loc)

    def test_a_city_in_another_country_than_the_row_is_left_off(self):
        # The stored scope is the classifier's reading of the whole string.
        self.assertIsNone(geo.job_geo("London", "ca"))

    def test_land_mask_is_served_and_sized(self):
        d = geo.land()
        self.assertEqual((d["land_w"], d["land_h"], d["land_deg"]), (180, 90, 2))
        import base64
        self.assertEqual(len(base64.b64decode(d["land"])), (180 * 90 + 7) // 8)
        self.assertIn("Natural Earth", d["source"])
        f = geo.land(fine=True)
        self.assertEqual((f["land_w"], f["land_h"], f["land_deg"]), (720, 360, 0.5))

    def test_land_mask_is_real_coastline(self):
        # Coastlines, not "near a city": the Sahara and Antarctica are land, open sea and the
        # Caspian are not, and a city-state survives at the fine grid.
        import base64

        def on(lat, lng, fine):
            d = geo.land(fine)
            bits, w, deg = base64.b64decode(d["land"]), d["land_w"], d["land_deg"]
            i = int((90 - lat) // deg) * w + int((lng + 180) // deg)
            return bool((bits[i >> 3] >> (i & 7)) & 1)
        for fine in (False, True):
            for lat, lng in [(23, 12), (-80, 0), (-75, 120), (78, -40), (21, 78)]:
                self.assertTrue(on(lat, lng, fine), (lat, lng, fine))
            for lat, lng in [(0, -30), (-40, -120), (30, 160), (55, -150)]:
                self.assertFalse(on(lat, lng, fine), (lat, lng, fine))
        self.assertFalse(on(42, 50.6, True))      # the Caspian
        self.assertTrue(on(1.35, 103.82, True))   # Singapore


class TestWiring(unittest.TestCase):
    def test_cards_carry_geo_from_the_shared_builder(self):
        self.assertIn('"geo": geo.job_geo(location, m_loc)', DASH)
        self.assertIn('elif path == "/api/map/land":', DASH)

    def test_cards_are_the_default_view(self):
        self.assertIn('if (FEED_VIEWS.indexOf(v) < 0) v = "cards";', TPL)
        self.assertIn('localStorage.getItem("guaq.feedView") || "cards"', TPL)

    def test_swipe_is_offered_only_on_phones(self):
        self.assertIn('if (v === "swipe" && !isPhone()) v = "cards";', TPL)
        # On a phone the card stack is the one "Cards" view; a wide screen keeps list + detail.
        self.assertIn('var opts = phone ? [["table", t("view_table")], ["swipe", t("view_cards")], ["map", t("view_map")]]', TPL)
        self.assertIn('if (v === "cards" && isPhone()) v = "swipe";', TPL)

    def test_rows_keep_the_card_hooks(self):
        # Save, apply and open run through the delegated .card[data-job] handlers.
        self.assertIn('<article class="card jrow" data-job="', TPL)
        row = TPL.split("function rowHTML(j){")[1].split("\nfunction ")[0]
        for hook in ("saveBtn(j)", 'data-apply="', 'data-detail="'):
            self.assertIn(hook, row)

    def test_map_uses_the_one_declared_tile_source(self):
        js = open(os.path.join(os.path.dirname(__file__), "..", "jobmap.js"), encoding="utf-8").read()
        self.assertIn("/api/map/pins", js)
        # One basemap (OpenFreeMap's OpenStreetMap vector tiles, via MapLibre). A second provider
        # or a keyed one is a privacy / sub-processor change and must be made on purpose.
        self.assertIn("https://tiles.openfreemap.org/styles/liberty", js)
        for host in ("tile.openstreetmap.org", "api.mapbox", "googleapis.com/maps", "maptiler"):
            self.assertNotIn(host, js.lower())

    def test_app_map_mounts_once_and_survives_rerenders(self):
        block = TPL.split("var JM_ROOT")[1].split("// ── Swipe")[0]
        self.assertIn("host.appendChild(JM_ROOT)", block)
        self.assertIn("fetch: authFetch", block)

    def test_map_api_is_wired(self):
        for route in ('"/api/map/pins"', '"/api/map/place"', '"/api/map/jobs"'):
            self.assertIn(route, DASH)

    def test_view_labels_exist_in_every_language(self):
        for key in ("view_table", "view_cards", "view_map", "view_swipe", "col_role",
                    "swipe_hint", "swipe_done", "swipe_skip"):
            self.assertEqual(TPL.count(" " + key + ': "'), 16, key)


if __name__ == "__main__":
    unittest.main()
