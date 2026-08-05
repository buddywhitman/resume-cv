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

def fetch_wwr_jobs() -> List[Dict[str, Any]]:
    import xml.etree.ElementTree as ET
    jobs = []
    urls = [
        "https://weworkremotely.com/categories/remote-full-stack-programming-jobs.rss",
        "https://weworkremotely.com/categories/remote-design-jobs.rss",
        "https://weworkremotely.com/categories/remote-management-and-finance-jobs.rss",
        "https://weworkremotely.com/categories/remote-sales-and-marketing-jobs.rss"
    ]
    for feed_url in urls:
        try:
            req = urllib.request.Request(feed_url, headers={"User-Agent": "Mozilla/5.0"})
            res = urllib.request.urlopen(req, timeout=10)
            xml_data = res.read()
            root = ET.fromstring(xml_data)
            for item in root.findall("./channel/item"):
                title_elem = item.find("title")
                link_elem = item.find("link")
                pubDate_elem = item.find("pubDate")
                
                title_text = title_elem.text if title_elem is not None else ""
                url_text = link_elem.text if link_elem is not None else ""
                date_text = pubDate_elem.text if pubDate_elem is not None else ""

                parts = title_text.split(":")
                company = parts[0].strip() if len(parts) > 1 else "Unknown"
                title = parts[1].strip() if len(parts) > 1 else title_text

                jobs.append({
                    "company": company,
                    "title": title,
                    "url": url_text,
                    "location": "Remote",
                    "posted_at": date_text[:16] if date_text else ""
                })
        except Exception as e:
            print(f"Error fetching WWR RSS {feed_url}: {e}")
    return jobs

def fetch_jobspresso_jobs() -> List[Dict[str, Any]]:
    import xml.etree.ElementTree as ET
    jobs = []
    try:
        req = urllib.request.Request("https://jobspresso.co/feed/", headers={"User-Agent": "Mozilla/5.0"})
        res = urllib.request.urlopen(req, timeout=10)
        xml_data = res.read()
        root = ET.fromstring(xml_data)
        for item in root.findall("./channel/item"):
            title_elem = item.find("title")
            link_elem = item.find("link")
            pubDate_elem = item.find("pubDate")
            
            title_text = title_elem.text if title_elem is not None else ""
            url_text = link_elem.text if link_elem is not None else ""
            date_text = pubDate_elem.text if pubDate_elem is not None else ""

            if ":" in title_text:
                parts = title_text.split(":", 1)
                company = parts[0].strip()
                job_title = parts[1].strip()
            elif " is hiring " in title_text:
                parts = title_text.split(" is hiring ", 1)
                company = parts[0].strip()
                job_title = parts[1].strip()
            else:
                company = "Remote Enterprise"
                job_title = title_text

            jobs.append({
                "company": company,
                "title": job_title,
                "url": url_text,
                "location": "Remote",
                "posted_at": date_text[:16] if date_text else ""
            })
    except Exception as e:
        print(f"Error fetching Jobspresso RSS: {e}")
    return jobs

def fetch_arbeitnow_jobs() -> List[Dict[str, Any]]:
    jobs = []
    try:
        req = urllib.request.urlopen("https://www.arbeitnow.com/api/job-board-api", timeout=10)
        data = json.loads(req.read().decode("utf-8"))
        for item in data.get("data", []):
            jobs.append({
                "company": item.get("company_name", "Unknown"),
                "title": item.get("title", ""),
                "url": item.get("url", ""),
                "location": item.get("location", "Europe/Remote"),
                "posted_at": str(item.get("created_at", ""))[:10]
            })
    except Exception as e:
        print(f"Error fetching Arbeitnow: {e}")
    return jobs

def ingest_aggregated_jobs():
    print("=" * 70)
    print("AGGREGATING MULTI-SOURCE GLOBAL JOB BOARDS (REMOTIVE, REMOTEOK, WWR, JOBSPRESSO, ARBEITNOW, ETC)")
    print("=" * 70)

    all_jobs = []
    all_jobs.extend(fetch_remotive_jobs())
    all_jobs.extend(fetch_remoteok_jobs())
    all_jobs.extend(fetch_wwr_jobs())
    all_jobs.extend(fetch_jobspresso_jobs())
    all_jobs.extend(fetch_arbeitnow_jobs())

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
