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
    "Neurology Specialty Sales Representative, Omaha, NE": "business/sales",
    "Mobile Associate - Retail Sales": "business/sales/retail_sales",
    "Account Executive": "business/sales/ae",
    "Assistant Director, Sales": "business/sales",
    "Staff Pharmacist - Accredo Fulfillment (Tempe, AZ)": "healthcare/pharma",
    "LPN - Night Shift": "healthcare/nursing",
    "Registered Nurse - ICU": "healthcare/nursing",
    "CNA": "healthcare/nursing",
    "Medical Assistant": "healthcare/allied_health",
    "Ultrasound Technician": "healthcare/allied_health",
    "Registered Behavior Technician, ABA Therapist": "healthcare/allied_health",
    "Physical Therapist (New grads are welcome!)": "healthcare/allied_health",
    "Lead Server": "hospitality/fnb",
    "Server": "hospitality/fnb",
    "Line Cook": "hospitality/fnb",
    "Executive Chef": "hospitality/fnb",
    "Front Desk Agent": "hospitality/hotel_ops",
    "Room Attendant": "hospitality/hotel_ops",
    "Valet Attendant (On-Call)": "hospitality/hotel_ops",
    "Hair Stylist / Colorist": "hospitality/beauty_wellness",
    "Freelance Makeup Artist": "hospitality/beauty_wellness",
    "Photographer": "design/photography",
    "Video Editor": "design/motion_video",
    "Art Director": "design/graphic",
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
    "Perception Engineer, LiDAR": "data_ai/ai_ml/cv",
    "Urban Planner": "public/urban",
}


class TestSectorTitles(unittest.TestCase):
    def test_each_title_lands_in_its_field(self):
        for title, want in {**EXPECT, **UNCHANGED}.items():
            with self.subTest(title=title):
                self.assertEqual(taxonomy.classify_category(title, BENEFITS), want)

    def test_benefits_paragraph_names_no_field(self):
        self.assertEqual(taxonomy.classify_category("Housekeeper", BENEFITS), "trades/cleaning")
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
            "Junior Resident - Medicine": "healthcare/physician",
            "DNB Trainee": "healthcare/physician",
            "Ward Boy": "healthcare/nursing",
            "Dietician": "healthcare/allied_health",
            "Area Business Manager": "business/sales",
            "Territory Business Manager": "business/sales",
            "Relationship Manager - Casa": "business/sales",
            "BDE": "business/sales",
            "Visualiser": "design/graphic",
            "Rotoscope Artist": "design/motion_video",
            "Assistant Director (Films)": "media/film_tv",
            "Radio Jockey": "media/film_tv",
            "Jewellery Designer": "design/industrial_design",
        }.items():
            with self.subTest(title=title):
                self.assertEqual(taxonomy.classify_category(title), want)

    def test_ambiguous_acronyms_stay_out(self):
        self.assertEqual(taxonomy.classify_category("CMO"), "")
        self.assertEqual(taxonomy.classify_category("Assistant Store Manager"), "hospitality/retail_ops")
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
            "Thumbnail Designer": "design/graphic",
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
        self.assertEqual(taxonomy.classify_category("Adidas Originals Store Manager"), "hospitality/retail_ops")
