import os
import psycopg2
from typing import List, Dict, Any

DB_DSN = os.getenv("DATABASE_URL", "postgresql://localhost/job_alerts")

def fetch_latest_unnotified_jobs(limit: int = 15) -> List[Dict[str, Any]]:
    """Fetches newly ingested high-matching jobs for instant notifications."""
    jobs = []
    try:
        conn = psycopg2.connect(DB_DSN)
        with conn.cursor() as cur:
            cur.execute("""
                SELECT company, title, url, location, industry_domain, role_type
                FROM jobs
                WHERE is_active = TRUE
                ORDER BY last_seen_at DESC
                LIMIT %s;
            """, (limit,))
            rows = cur.fetchall()
            for r in rows:
                jobs.append({
                    "company": r[0],
                    "title": r[1],
                    "url": r[2],
                    "location": r[3],
                    "domain": r[4],
                    "role_type": r[5]
                })
        conn.close()
    except Exception as e:
        print(f"Error fetching unnotified jobs: {e}")
    return jobs

def format_email_digest(jobs: List[Dict[str, Any]]) -> str:
    """Formats HTML email digest of newly matched jobs."""
    html = ["<h2>⚡ Universal Off-Campus Job Alerts Digest</h2><ul>"]
    for j in jobs:
        html.append(f"<li><strong>[{j['company']}]</strong> <a href='{j['url']}'>{j['title']}</a> - <em>{j['location']}</em> ({j['domain'].upper()})</li>")
    html.append("</ul>")
    return "".join(html)

if __name__ == "__main__":
    latest = fetch_latest_unnotified_jobs(5)
    print(f"Fetched {len(latest)} latest jobs for notification digest:")
    for j in latest:
        print(f"  • [{j['company']}] {j['title']} -> {j['url']}")
