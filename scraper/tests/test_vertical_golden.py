"""100 titles that used to be easy to misfile, 25 each from sales, creative, healthcare and hospitality with trades (#84).

Labelled by hand before the tagger was run on them. Each is the category a person in that job would look under; "a|b"
means either is right. (Sales Engineer took a second answer afterwards: the tree has a "Solutions & Sales Engineering" card.) The bar is 98 of 100, and no title may land in a different field altogether."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

GOLDEN = {
    "sales": """
        Sales Engineer = engineering/software/solutions|business/sales
        Pre-Sales Solutions Consultant = business/sales|engineering
        Technical Sales Representative - Pumps & Valves = business/sales
        Key Account Manager, Modern Trade = business/sales
        Strategic Account Executive, Healthcare = business/sales/ae
        Medical Device Sales Representative = business/sales
        Pharmaceutical Sales Specialist - Oncology = business/sales
        Enterprise Account Executive (Cybersecurity) = business/sales/ae
        Business Development Representative - Data Platform = business/sales|business/bd_strategy
        Area Sales Manager - Building Materials = business/sales
        Inside Sales Associate = business/sales
        Outbound SDR (German speaking) = business/sales/sdr
        Channel Partner Manager = business/sales/channel
        Sales Operations Analyst = business/sales/sales_ops
        Revenue Operations Manager = business/sales/sales_ops
        Commercial Lead, Energy = business
        Car Sales Executive = business/sales|trades/auto_trade
        Retail Sales Associate - Part Time = business/sales/retail_sales|hospitality/retail_ops
        Territory Manager - Dental Implants = business/sales
        Real Estate Sales Agent = business/sales|operations|finance
        Insurance Sales Advisor = business/sales|finance
        Director of Sales, Hotels = business/sales
        Sales Enablement Manager = business/sales
        Customer Success Manager, Enterprise = business/customer/cs
        Field Sales Executive - FMCG = business/sales
    """,
    "creative": """
        Video Editor - Short Form = media/film_tv|design/motion_video|media/creator
        Motion Graphics Designer = design/motion_video
        3D Character Artist = media/gaming/game_art|design/motion_video
        Producer, Documentary Series = media/film_tv
        Casting Assistant = media/film_tv
        Copywriter (Performance Ads) = design/writing|business/marketing
        UX Writer = design/writing|design/product_design
        Photographer - E-commerce Studio = design/photography
        Sound Designer = design/audio
        Podcast Producer = design/audio|media
        Art Director, Advertising = design/graphic|business/marketing|design
        Packaging Designer = design/graphic|design/industrial_design
        Industrial Designer, Consumer Products = design/industrial_design
        Product Designer, Payments = design/product_design
        News Anchor = media/journalism
        Sub Editor = media/journalism|design/writing
        Camera Operator = media/film_tv
        Colorist = media/film_tv|design/motion_video
        VFX Compositor = media/film_tv|design/motion_video
        Social Media Content Creator = media/creator|business/marketing/social
        Game Level Designer = media/gaming
        Costume Designer = media/film_tv|design
        Screenwriter = media/film_tv/screenwriting
        Illustrator, Children's Books = design/graphic
        Graphic Designer, Healthcare Marketing = design/graphic
    """,
    "healthcare": """
        Registered Nurse - ICU Nights = healthcare/nursing
        Certified Registered Nurse Anesthetist = healthcare/nursing
        Nurse Practitioner, Cardiology = healthcare/nursing
        Travel RN Labor & Delivery = healthcare/nursing
        Consultant Anaesthetist = healthcare/physician/anaesthesia
        Consultant Psychiatrist = healthcare/physician/psych
        Hospitalist Physician = healthcare/physician
        Resident Medical Officer = healthcare/physician
        Dental Hygienist = healthcare/allied_health|healthcare/physician/dental
        Sonographer = healthcare/allied_health
        Phlebotomist = healthcare/allied_health
        Physical Therapist Assistant = healthcare/allied_health
        Speech Language Pathologist - Schools = healthcare/allied_health
        Medical Coder = healthcare/health_admin
        Patient Access Representative = healthcare/health_admin
        Paramedic = healthcare/emergency
        Pharmacist - Retail = healthcare/pharma
        Pharmacy Technician = healthcare/pharma|healthcare/allied_health
        Clinical Research Coordinator = healthcare/pharma/clinical_research
        Regulatory Affairs Specialist, Medical Devices = healthcare/pharma/reg_affairs
        Veterinary Technician = healthcare/veterinary
        Healthcare Assistant - Nights = healthcare
        Epidemiologist = healthcare/public_health
        Radiologic Technologist = healthcare/allied_health|healthcare/physician/radiology
        Occupational Therapist = healthcare/allied_health
    """,
    "hospitality_trades": """
        Sous Chef = hospitality/fnb
        Commis Chef - Pastry = hospitality/fnb
        Kitchen Porter = hospitality/fnb
        Restaurant General Manager = hospitality/fnb
        Barista = hospitality/fnb
        Guest Services Agent = hospitality/hotel_ops
        Night Auditor = hospitality/hotel_ops
        Housekeeping Supervisor = hospitality/hotel_ops|trades/cleaning
        Hotel General Manager = hospitality/hotel_ops
        Concierge = hospitality/hotel_ops
        Hair Stylist = hospitality/beauty_wellness
        Spa Therapist = hospitality/beauty_wellness
        Banquet Server = hospitality
        Wedding & Events Coordinator = hospitality/events
        Travel Consultant = hospitality/travel
        Store Manager = hospitality/retail_ops|business/sales/retail_sales
        Cabin Crew = operations/maritime_aviation/aviation_crew
        HVAC Technician = trades/mech_trade
        Journeyman Electrician = trades/electrical_trade
        Plumber = trades/mech_trade|trades/construction
        Carpenter = trades/construction
        CDL Class A Truck Driver = trades/driving
        Welder (TIG) = trades/mech_trade
        Automotive Technician = trades/auto_trade
        Armed Security Officer = trades/security_services
    """,
}


def cases():
    for group, text in GOLDEN.items():
        for line in text.strip().splitlines():
            title, want = (x.strip() for x in line.rsplit(" = ", 1))
            yield group, title, want.split("|")


class VerticalGolden(unittest.TestCase):
    def test_98_of_100_land_where_a_person_in_that_job_would_look(self):
        import scraper
        wrong, n = [], 0
        for group, title, want in cases():
            n += 1
            got = scraper.JobPosting(target_id="t", company="Acme", title=title, url="https://x.test/1", location="London, UK",
                                     job_id="1").category_path or ""
            if not any(got == w or got.startswith(w + "/") for w in want):
                wrong.append(f"{title}: {got or 'nothing'}, not {' or '.join(want)}")
        self.assertEqual(n, 100)
        self.assertLessEqual(len(wrong), 2, "\n" + "\n".join(wrong))

    def test_real_titles_that_were_wrong_on_1_january_2027(self):
        """From 1,767 titles on NHS Jobs and a drug maker's board: ward staff filed as doctors, doctors as business
        consultants, marketing as medicine, and French heads of things as cooks."""
        from taxonomy import classify_category
        for title, want in (
                ("Consultant Gastroenterologist", "healthcare/physician/gastro"), ("Consultant Anaesthetist with an interest in Paediatrics", "healthcare/physician/anaesthesia"),
                ("Consultant Cardiologist", "healthcare/physician/cardio"), ("Consultant", "business/consulting"),
                ("Staff Nurse, Cardiology", "healthcare/nursing/specialty_nurse"), ("Specialist Pharmacist - Oncology", "healthcare/pharma/pharmacist"),
                ("Specialist Physiotherapist- Oncology and Haematology", "healthcare/allied_health/physio"), ("Senior Cardiac Physiologist", "healthcare/allied_health/cardio_resp"),
                ("Specialty Representative, Psychiatry - Plano, TX", "business/sales/pharma_sales"), ("Associate Director, Marketing - Oncology", "business/marketing/mktg_mgmt"),
                ("Senior Specialist or Manager, Pharmacovigilance, Oncology", "healthcare/pharma/pv"), ("Cardiology Manager", "healthcare"),
                ("Brand Manager(s) Immunology (Dermatology or Rheumatology)", "business/marketing/brand_mktg"),
                ("Consultant Clinical Oncologist", "healthcare/physician/onco"), ("Salaried GP / GP Partner", "healthcare/physician/gp"),
                ("Außendienstmitarbeiter Onkologie (all genders)", "business/sales"), ("Chef.fe d'équipe DSP Purification", ""), ("Chef de programme, AbbVie Care", ""),
                ("Chef de projet IT H/F", "product/program/it_delivery"), ("Chef(fe) de Chantier Tuyauterie", "trades/construction/site_mgmt"),
                ("Chef de Partie", "hospitality/fnb/chefs"), ("Chef de cuisine", "hospitality/fnb/chefs"), ("Head Chef", "hospitality/fnb/chefs")):
            self.assertEqual(classify_category(title), want, title)

    def test_everyday_titles_that_had_no_category(self):
        """The commonest of the 2,767 untagged titles among 15,913 from 260 boards: a role with no category reaches nobody."""
        from taxonomy import classify_category
        for title, want in (
                ("Infirmier Diplômé d'Etat - Cardiologie (H/F)", "healthcare/nursing/specialty_nurse"), ("Aide-soignant - Réanimation (H/F)", "healthcare/nursing/care_assistant"),
                ("Pflegefachkraft Forensische Psychiatrie (m/w/d)", "healthcare/nursing/mental_health_nurse"), ("Facharzt forensisch-psychiatrische Ambulanz (m/w/d)", "healthcare/physician/psych"),
                ("Conseiller(e) de vente en CDD (h/f/nb)", "business/sales/retail_sales"), ("Agent·e de ventes - Granby", "business/sales/retail_sales"),
                ("Verkoopmedewerker Schiphol Airport", "business/sales/retail_sales"), ("ADDETTO/A VENDITE 8H WEEKEND", "business/sales/retail_sales"),
                ("Hôte de caisse et services (H/F) CDD", "hospitality/retail_ops/cashiers"), ("Filialleiter/in (a) 100%", "hospitality/retail_ops/store_mgmt"),
                ("Agentes de Rampa - Aeropuerto de Bilbao", "operations/maritime_aviation/ground_ops"), ("Steuerberater:in (all genders)", "finance/tax"),
                ("Acheteur Catégorie - Textile (H/F)", "operations/supply_chain/procurement"), ("Chargé·e de projets, Événements corporatifs", "product/program"),
                ("Senior Systems Administrator", "engineering/it_support/sysadmin"), ("Staff Global Supply Manager", "operations/supply_chain/procurement"),
                ("Press Operator 2 - 2nd shift", "operations/manufacturing/prod_ops"), ("Principal, Program Management", "product/program/program_mgmt"),
                ("Specialist Seller, Enterprise Core (AI Products)", "business/sales"), ("Care Coordinator, RN (MSHO)", "healthcare/nursing/clinic_nurse"),
                ("Sr Compensation Manager, International", "people/comp_ben"), ("AWS Account Director", "business/sales/sales_mgmt")):
            self.assertEqual(classify_category(title), want, title)


if __name__ == "__main__":
    unittest.main()
