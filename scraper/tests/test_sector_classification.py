"""Sales, creative, clinical and hospitality titles land in their own field.

Measured on the live index before this: a sales profile saw engineering first, "Lead Server"
and "Housekeeper" were filed under dentistry (the benefits paragraph says "medical, dental"),
"Mobile Associate - Retail Sales" was a mobile engineer, photographers had no field, and
"Assistant Director, Sales" or a hair "Colorist" were film/video roles.
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

import taxonomy  # noqa: E402

BENEFITS = "We offer medical, dental and vision insurance, 401(k) and PTO. Join our team."

EXPECT = {
    "Neurology Specialty Sales Representative, Omaha, NE": "business/sales/pharma_sales",
    "Mobile Associate - Retail Sales": "business/sales/retail_sales",
    "Account Executive": "business/sales/ae",
    "Assistant Director, Sales": "business/sales/sales_mgmt",
    "Staff Pharmacist - Accredo Fulfillment (Tempe, AZ)": "healthcare/pharma/pharmacist",
    "LPN - Night Shift": "healthcare/nursing/practical_nurse",
    "Registered Nurse - ICU": "healthcare/nursing/icu",
    "CNA": "healthcare/nursing/care_assistant",
    "Medical Assistant": "healthcare/allied_health/med_assistant",
    "Ultrasound Technician": "healthcare/allied_health/imaging",
    "Registered Behavior Technician, ABA Therapist": "healthcare/allied_health/behaviour",
    "Physical Therapist (New grads are welcome!)": "healthcare/allied_health/physio",
    "Lead Server": "hospitality/fnb/servers",
    "Server": "hospitality/fnb/servers",
    "Line Cook": "hospitality/fnb/cooks",
    "Executive Chef": "hospitality/fnb/chefs",
    "Front Desk Agent": "hospitality/hotel_ops/front_office",
    "Room Attendant": "hospitality/hotel_ops/hotel_housekeeping",
    "Valet Attendant (On-Call)": "hospitality/hotel_ops/valet_bell",
    "Hair Stylist / Colorist": "hospitality/beauty_wellness/hair",
    "Freelance Makeup Artist": "hospitality/beauty_wellness/nails_makeup",
    "Photographer": "design/photography",
    "Video Editor": "design/motion_video/video_editing",
    "Art Director": "design/graphic/art_direction",
    "First Assistant Director": "media/film_tv/film_prod",
    "Social Media Content Creator": "business/marketing/social",
    # Geospatial: its own leaf, not urban policy, civil or unclassified.
    "GIS Analyst": "engineering/core_eng/geospatial",
    "Senior GIS Developer": "engineering/core_eng/geospatial",
    "Remote Sensing Scientist": "engineering/core_eng/geospatial",
    "Photogrammetry Engineer": "engineering/core_eng/geospatial",
    "Land Surveyor": "engineering/core_eng/geospatial",
    "Survey Technician I": "engineering/core_eng/geospatial",
    "LiDAR Processing Technician": "engineering/core_eng/geospatial",
    "Cartographer": "engineering/core_eng/geospatial",
    "GIS Solution Engineer - Local Government": "engineering/core_eng/geospatial",
}

# The role-noun rule must not drag engineering titles out of engineering.
UNCHANGED = {
    "Software Engineer, Mobile": "engineering/software/mobile",
    "Senior Backend Engineer": "engineering/software/backend",
    "AI Architect": "data_ai/ai_ml",
    "Principal Security Researcher (Cortex - AgentiX)": "engineering/security",
    "Fullstack Architect": "engineering/software/fullstack",
    # "GIS" is also gas-insulated switchgear; "mapping specialist" is also cardiac EP mapping.
    "Offer Engineer - Gas Insulated Switchgear": "engineering/core_eng/energy",
    "Quantity Surveyor": "engineering/core_eng/civil",
    "Associate Director - Building Surveying": "engineering/core_eng/civil",
    "Senior Project Surveyor (Social Infrastructure)": "engineering/core_eng/civil",
    "2027 UK Degree Apprenticeship Programme: Quantity Surveying": "engineering/core_eng/civil",
    "Perception Engineer, LiDAR": "data_ai/ai_ml/cv",
    "Urban Planner": "public/urban",
}


GIS_DESC = ("You will build maps in ArcGIS Pro and QGIS, maintain the enterprise geodatabase "
            "and run spatial analysis on parcel data.")
LIDAR_DESC = "Process LiDAR point clouds in TerraScan and produce orthophotos using photogrammetry."


class TestGeospatialFromDescription(unittest.TestCase):
    """A generic title whose description names three geospatial tools is a geospatial job;
    a specific software, sales or clinical title is not moved by the same description."""

    def test_generic_titles_move(self):
        for title, desc in [("Analyst", GIS_DESC), ("Data Analyst", GIS_DESC),
                            ("Project Engineer", LIDAR_DESC), ("Technician", LIDAR_DESC),
                            ("Consultant - Gas and Electric", GIS_DESC)]:
            with self.subTest(title=title):
                self.assertEqual(taxonomy.classify_category(title, desc), taxonomy.GEOSPATIAL_PATH)

    def test_specific_titles_stay(self):
        for title, want in [("Senior Backend Engineer", "engineering/software/backend"),
                            ("Registered Nurse", "healthcare/nursing"),
                            ("Account Executive", "business/sales/ae")]:
            with self.subTest(title=title):
                self.assertEqual(taxonomy.classify_category(title, GIS_DESC), want)

    def test_one_mention_or_switchgear_is_not_enough(self):
        self.assertNotEqual(taxonomy.classify_category(
            "Analyst", "Our platform serves ArcGIS Online customers."), taxonomy.GEOSPATIAL_PATH)
        self.assertNotEqual(taxonomy.classify_category(
            "Field Service Engineer", "Commissioning of GIS substations and switchgear."),
            taxonomy.GEOSPATIAL_PATH)

    def test_gis_tools_are_skills(self):
        import hierarchical_tagger as h
        got = set(h.extract_skills(
            "experience with arcgis pro, qgis, postgis, gdal, google earth engine, erdas imagine "
            "and envi; lidar and gnss / gps surveying with a total station"))
        self.assertTrue({"arcgis pro", "qgis", "postgis", "gdal", "google earth engine",
                         "erdas imagine", "envi", "lidar", "total station"} <= got, got)
        self.assertNotIn("envi", h.extract_skills("our environment is fast paced; envision more"))


class TestSectorTitles(unittest.TestCase):
    def test_each_title_lands_in_its_field(self):
        for title, want in {**EXPECT, **UNCHANGED}.items():
            with self.subTest(title=title):
                self.assertEqual(taxonomy.classify_category(title, BENEFITS), want)

    def test_benefits_paragraph_names_no_field(self):
        self.assertEqual(taxonomy.classify_category("Housekeeper", BENEFITS), "trades/cleaning/housekeepers")
        self.assertNotIn("dental", taxonomy.classify_category("Team Lead", BENEFITS))

    def test_server_engineer_is_still_engineering(self):
        self.assertTrue(taxonomy.classify_category("Senior Server Engineer").startswith("engineering"))


class TestBroadFieldsBecomeCategories(unittest.TestCase):
    """Profiles from the older onboarding store "Sales"/"Healthcare" as fields, not categories."""

    def test_labels(self):
        f = taxonomy.categories_for_fields
        self.assertEqual(f(["Sales"]), ["business/sales"])
        self.assertEqual(f(["Healthcare"]), ["healthcare"])
        self.assertEqual(f(["Creative"]), ["design", "media"])
        self.assertEqual(f(["Film, TV & Broadcast"]), ["media/film_tv"])
        self.assertEqual(f(["Nursing & Patient Care"]), ["healthcare/nursing"])
        self.assertEqual(f(["nonsense label"]), [])

    def test_feed_ranks_a_fields_only_profile_by_its_field(self):
        import dashboard
        groups = dashboard._field_groups({"fields": ["Sales"]})
        self.assertTrue(groups, "a fields-only profile must still have a field to rank by")
        self.assertIn("business/sales", groups[0][0])


if __name__ == "__main__":
    unittest.main()


class TestWorkArrangementFromDescription(unittest.TestCase):
    """Description words that are not about the job no longer make it remote: ~15% of
    healthcare rows were on-site clinical roles tagged remote, which ranked them as a match
    for every city."""

    def test_incidental_mentions_are_not_remote(self):
        import hierarchical_tagger as h
        c = h.classify_work_arrangement
        self.assertEqual(c("Medical Screener", "USA - WI - Pewaukee",
                           "Please take this virtual tour of our Plasma Donation Centers."), "unspecified")
        self.assertNotEqual(c("Physician", "Los Angeles, CA",
                              "Telework eligible No Remote job No. Includes home-based care."), "remote")
        self.assertEqual(c("Engineer", "NYC", "We run a hybrid cloud platform."), "unspecified")

    def test_stated_arrangements_still_count(self):
        import hierarchical_tagger as h
        c = h.classify_work_arrangement
        self.assertEqual(c("Engineer", "Remote - US", ""), "remote")
        self.assertEqual(c("Engineer", "San Francisco", "This is a fully remote position."), "remote")
        self.assertEqual(c("Nurse Case Manager", "Austin", "You will work from home."), "remote")
        self.assertEqual(c("Engineer", "NYC", "Hybrid role, 3 days a week in office."), "hybrid")

    def test_a_reread_posting_can_clear_remote(self):
        import refresh_postings as rp
        self.assertEqual(rp.changes({"work_arrangement": "remote"}, {"work_arrangement": "unspecified"}),
                         {"work_arrangement": ("remote", "unspecified")})
        self.assertEqual(rp.changes({"org_type": "mnc"}, {"org_type": "unspecified"}), {})


class TestIndianTitles(unittest.TestCase):
    """Indian usage: pharma field sales (ABM/TBM), bank account sales (RM - CASA), resident
    doctors, ward staff, agency visualisers, VFX roles. Ambiguous acronyms stay unmatched."""

    def test_titles(self):
        for title, want in {
            "Junior Resident - Medicine": "healthcare/physician/junior_doctor",
            "DNB Trainee": "healthcare/physician/junior_doctor",
            "Ward Boy": "healthcare/nursing/care_assistant",
            "Dietician": "healthcare/allied_health/nutrition",
            "Area Business Manager": "business/sales/pharma_sales",
            "Territory Business Manager": "business/sales/pharma_sales",
            "Relationship Manager - Casa": "business/sales/insurance_sales",
            "BDE": "business/sales",
            "Visualiser": "design/graphic/graphic_designers",
            "Rotoscope Artist": "design/motion_video/vfx_3d",
            "Assistant Director (Films)": "media/film_tv",
            "Radio Jockey": "media/film_tv",
            "Jewellery Designer": "design/industrial_design/fashion",
        }.items():
            with self.subTest(title=title):
                self.assertEqual(taxonomy.classify_category(title), want)

    def test_ambiguous_acronyms_stay_out(self):
        self.assertEqual(taxonomy.classify_category("CMO"), "")
        self.assertEqual(taxonomy.classify_category("Assistant Store Manager"), "hospitality/retail_ops/store_mgmt")
        self.assertNotEqual(taxonomy.classify_category("Online Editor - News"), "design/motion_video")


class TestGtmAndCreatorTitles(unittest.TestCase):
    """Outsourced-sales/GTM agency titles and studio, streaming and creator-economy titles.
    Measured before shipping: 0.12% of 40k live titles moved, every move one of these."""

    def test_titles(self):
        for title, want in {
            "Account Development Representative": "business/sales/sdr",
            "Outbound Cold Caller": "business/sales/sdr",
            "Appointment Setter": "business/sales/sdr",
            "Business Development Associate (Freshers)": "business/sales/sdr",
            "GTM Engineer": "business/sales/sales_ops",
            "Channel Account Manager - KSA": "business/sales/channel",
            "Demand Generation Manager (North America)": "business/marketing/growth",
            "Video Essayist": "media/creator",
            "YouTuber": "media/creator",
            "Influencer Talent Manager": "media/creator",
            "Thumbnail Designer": "design/graphic/presentation",
            "Script Supervisor": "media/film_tv/film_prod",
            "Researcher - Documentaries": "media/film_tv/film_prod",
            "Head of Content, Originals": "media/film_tv/film_prod",
        }.items():
            with self.subTest(title=title):
                self.assertEqual(taxonomy.classify_category(title), want)

    def test_ambiguous_words_stay_where_they_were(self):
        # HR talent management and influencer *marketing* are not creator roles; Adidas
        # Originals is a store.
        self.assertEqual(taxonomy.classify_category("Talent Manager"), "people")
        self.assertEqual(taxonomy.classify_category("Influencer Marketing Executive"), "business/marketing/social")
        self.assertEqual(taxonomy.classify_category("Adidas Originals Store Manager"), "hospitality/retail_ops/store_mgmt")
