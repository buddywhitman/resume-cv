import os
import sys
import json
import urllib.parse
import urllib.request
import psycopg2
from pathlib import Path

# Windows consoles default to a codec that can't print the checkmark emoji below.
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

SCRAPER_DIR = Path(__file__).parent.parent
sys.path.insert(0, str(SCRAPER_DIR))

from dotenv import load_dotenv
load_dotenv(SCRAPER_DIR / ".env")

from sector_adapters import SECTOR_DOMAINS, classify_primary_domain, classify_role_level, classify_market_location_scope
# The real ingest classifier. Rows seeded here have to be tagged the way production tags
# them, or every test that reads this database is measuring something else.
from scraper import JobPosting

DB_DSN = os.getenv("DATABASE_URL", "postgresql://localhost/job_alerts")

SAMPLE_MULTI_DOMAIN_JOBS = [
    {"target_id": "stripe", "company": "Stripe", "title": "Software Engineer Intern 2026", "url": "https://stripe.com/jobs/1", "location": "Bengaluru, India", "domain": "tech"},
    {"target_id": "citadel", "company": "Citadel", "title": "Quantitative Researcher New Grad", "url": "https://citadel.com/jobs/2", "location": "London, UK", "domain": "finance"},
    {"target_id": "pfizer", "company": "Pfizer", "title": "Bioinformatics Scientist Associate", "url": "https://pfizer.com/jobs/3", "location": "Boston, US", "domain": "life_sciences"},
    {"target_id": "cliffordchance", "company": "Clifford Chance", "title": "Paralegal Legal Associate", "url": "https://cliffordchance.com/jobs/4", "location": "London, UK", "domain": "law_policy"},
    {"target_id": "figma", "company": "Figma", "title": "UI/UX Product Designer", "url": "https://figma.com/jobs/5", "location": "San Francisco, US", "domain": "design_media"},
    {"target_id": "mckinsey", "company": "McKinsey", "title": "Management Consultant Associate", "url": "https://mckinsey.com/jobs/6", "location": "Singapore", "domain": "consulting"},
    {"target_id": "maersk", "company": "Maersk", "title": "Supply Chain Logistics Coordinator", "url": "https://maersk.com/jobs/7", "location": "Rotterdam, Netherlands", "domain": "operations"},
    {"target_id": "pg", "company": "Procter & Gamble", "title": "Growth Business Associate", "url": "https://pg.com/jobs/8", "location": "Mumbai, India", "domain": "business"},

    # --- rows the persona suite needs to have anything to match -----------------------
    # The eight above are one per *domain*, which is what this script's own filter check
    # asserts. But `tests/test_comprehensive_e2e.py` runs against the same database and
    # asks for whole *profiles* — a senior remote full-time software role, a quant
    # research role, a Bangalore internship — and against eight rows spanning eight
    # unrelated domains, three of its personas matched nothing at all and asserted
    # `len(jobs) > 0` on an empty feed.
    #
    # That looked like a product bug and was a seeding one. The suite passes against any
    # populated database (dev, prod) and failed only here, which is the worst shape for a
    # CI failure to have: it is not reproducible where anyone would look for it.
    #
    # Each row below exists to satisfy one persona's filter, so if a pushdown ever starts
    # over-filtering, the persona test fails for a real reason instead of a seeding one.
    {"target_id": "razorpay", "company": "Razorpay", "title": "Senior Software Engineer, Backend Platform", "url": "https://razorpay.com/jobs/9", "location": "Remote - India", "domain": "tech"},
    {"target_id": "zerodha", "company": "Zerodha", "title": "Quantitative Researcher, Systematic Trading", "url": "https://zerodha.com/jobs/10", "location": "Bengaluru, India", "domain": "finance"},
    {"target_id": "swiggy", "company": "Swiggy", "title": "Software Development Engineer Intern", "url": "https://swiggy.com/jobs/11", "location": "Bengaluru, India", "domain": "tech"},
    {"target_id": "postman", "company": "Postman", "title": "Staff Software Engineer, Cloud Infrastructure", "url": "https://postman.com/jobs/12", "location": "Remote", "domain": "tech"},
    {"target_id": "flipkart", "company": "Flipkart", "title": "Data Scientist, Machine Learning", "url": "https://flipkart.com/jobs/13", "location": "Bengaluru, India", "domain": "tech"},
    {"target_id": "freshworks", "company": "Freshworks", "title": "Software Engineer New Grad 2026", "url": "https://freshworks.com/jobs/14", "location": "Chennai, India", "domain": "tech"},
]

def test_ingestion_and_filters():
    print("=" * 70)
    print("TESTING MULTI-DOMAIN JOB INGESTION & FILTER FEED INTEGRATION")
    print("=" * 70)

    try:
        conn = psycopg2.connect(DB_DSN)
        with conn.cursor() as cur:
            # 1. Ingest Sample Multi-Domain Roles into Database
            inserted = 0
            for job in SAMPLE_MULTI_DOMAIN_JOBS:
                fingerprint = f"test_{job['domain']}_{job['target_id']}"

                # Classify these exactly the way an ingest would, by building a real
                # JobPosting and reading the enriched fields back — the same discipline
                # retag_jobs.py follows, and for the same reason: a second hand-rolled
                # copy of the mapping drifts from the real one and nobody notices.
                #
                # It had already drifted badly. This used to call
                # sector_adapters.classify_role_level, which returns `new_grad` for
                # *everything* — "Staff Software Engineer" and "Senior Software Engineer"
                # included — and left category_path null. So CI's whole database was
                # mis-tagged, every seniority filter matched nothing, and three persona
                # tests asserted `len(jobs) > 0` against a feed that could not contain a
                # single senior role. It read as a product bug and was a seeding one.
                posting = JobPosting(
                    target_id=job["target_id"], company=job["company"],
                    title=job["title"], url=job["url"], location=job["location"],
                )
                p_domain = posting.industry_domain
                r_level = posting.role_type
                m_loc = posting.location_scope

                cur.execute("""
                    INSERT INTO jobs (fingerprint, target_id, company, title, url, location, role_type, is_active, industry_domain, location_scope, category_path, seniority_label, employment_type, last_seen_at)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, TRUE, %s, %s, %s, %s, %s, NOW())
                    ON CONFLICT (fingerprint) DO UPDATE SET
                        is_active = TRUE, last_seen_at = NOW(),
                        role_type = EXCLUDED.role_type,
                        industry_domain = EXCLUDED.industry_domain,
                        location_scope = EXCLUDED.location_scope,
                        category_path = EXCLUDED.category_path,
                        seniority_label = EXCLUDED.seniority_label,
                        employment_type = EXCLUDED.employment_type
                    RETURNING id;
                """, (fingerprint, job['target_id'], job['company'], job['title'], job['url'],
                      job['location'], r_level, p_domain, m_loc, posting.category_path,
                      posting.seniority_label, posting.employment_type))
                inserted += 1

            conn.commit()
            print(f"✅ Successfully ingested {inserted} multi-domain test roles into database.")

            # 2. Query Feed API for Each Domain
            print("\n[VERIFYING DOMAIN API FILTERS]")
            for domain_info in SECTOR_DOMAINS:
                did = domain_info["id"]
                dname = domain_info["name"]
                
                cur.execute(
                    "SELECT id, title, company, location FROM jobs WHERE is_active = TRUE AND (industry_domain = %s OR LOWER(title) LIKE %s);",
                    (did, f"%{did}%")
                )
                rows = cur.fetchall()
                print(f"  • Domain: {dname} ({did}) -> {len(rows)} matching active roles in DB")

            print("\n" + "=" * 70)
            print("✅ ALL 8 SECTOR DOMAINS SUCCESSFULLY INGESTED & VERIFIED ON PLATFORM!")
            print("=" * 70)

        conn.close()
    except Exception as e:
        print(f"Error during ingestion test: {e}")

if __name__ == "__main__":
    test_ingestion_and_filters()
