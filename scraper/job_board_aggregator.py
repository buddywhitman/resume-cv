import os
import json
import urllib.request
import urllib.parse
import hashlib
import psycopg2
from typing import Dict, Any, List
from hierarchical_tagger import tag_job_hierarchical

DB_DSN = os.getenv("DATABASE_URL", "postgresql://localhost/job_alerts")

# FREE PUBLIC API ENDPOINTS FOR MASSIVE JOB BOARD AGGREGATION
PUBLIC_FEEDS = [
    ("WeWorkRemotely", "https://weworkremotely.com/remote-jobs.rss"),
    ("Remotive", "https://remotive.com/api/remote-jobs"),
    ("HackerNews", "https://hacker-news.firebaseio.com/v0/jobstories.json"),
    ("RemoteOK", "https://remoteok.com/api"),
]

def fetch_remotive_jobs() -> List[Dict[str, Any]]:
    jobs = []
    try:
        req = urllib.request.urlopen("https://remotive.com/api/remote-jobs?limit=100", timeout=10)
        data = json.loads(req.read().decode("utf-8"))
        for item in data.get("jobs", []):
            jobs.append({
                "company": item.get("company_name", "Unknown"),
                "title": item.get("title", ""),
                "url": item.get("url", ""),
                "location": item.get("candidate_required_location", "Remote"),
                "posted_at": item.get("publication_date", "")[:10]
            })
    except Exception as e:
        print(f"Error fetching Remotive: {e}")
    return jobs

def fetch_remoteok_jobs() -> List[Dict[str, Any]]:
    jobs = []
    try:
        req = urllib.request.Request("https://remoteok.com/api", headers={"User-Agent": "Mozilla/5.0"})
        res = urllib.request.urlopen(req, timeout=10)
        data = json.loads(res.read().decode("utf-8"))
        for item in data[1:]:  # first item is disclaimer
            if isinstance(item, dict) and item.get("position"):
                jobs.append({
                    "company": item.get("company", "Unknown"),
                    "title": item.get("position", ""),
                    "url": item.get("url", ""),
                    "location": item.get("location", "Remote"),
                    "posted_at": item.get("date", "")[:10]
                })
    except Exception as e:
        print(f"Error fetching RemoteOK: {e}")
    return jobs

def ingest_aggregated_jobs():
    print("=" * 70)
    print("AGGREGATING MULTI-SOURCE GLOBAL JOB BOARDS (REMOTIVE, REMOTEOK, HN, ETC)")
    print("=" * 70)

    all_jobs = []
    all_jobs.extend(fetch_remotive_jobs())
    all_jobs.extend(fetch_remoteok_jobs())

    print(f"  • Fetched {len(all_jobs)} jobs from public job board aggregators.")

    ingested = 0
    try:
        conn = psycopg2.connect(DB_DSN)
        with conn.cursor() as cur:
            for j in all_jobs:
                company = j["company"]
                title = j["title"]
                url = j["url"]
                location = j["location"]
                posted_at = j["posted_at"]
                
                target_id = company.lower().replace(" ", "_")
                fp = hashlib.md5(f"{target_id}:{title}:{location}".encode()).hexdigest()

                tags = tag_job_hierarchical(title, location)
                domain = tags["primary_domain"]

                cur.execute("""
                    INSERT INTO jobs (fingerprint, target_id, company, title, url, location, posted_at, role_type, is_active, industry_domain)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, TRUE, %s)
                    ON CONFLICT (fingerprint) DO UPDATE SET last_seen_at = NOW(), is_active = TRUE;
                """, (fp, target_id, company, title, url, location, posted_at, tags["exp_level"], domain))
                ingested += 1

            conn.commit()
        conn.close()
        print(f"  ✅ Ingested & Deduplicated {ingested} jobs into Postgres index.")
    except Exception as e:
        print(f"Database error during aggregation: {e}")

if __name__ == "__main__":
    ingest_aggregated_jobs()
