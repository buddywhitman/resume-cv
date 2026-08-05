import os
import re
import psycopg2

DB_DSN = os.getenv("DATABASE_URL", "postgresql://localhost/job_alerts")
NOISE_NAV_RE = re.compile(r"\b(cookie|privacy|terms|impressum|contact\s+us|about\s+us|rights\s+reserved|home|investors|sustainability|who\s+we\s+are|news|media|data\s+subject|login|sign\s+in|navigation|copyright|disclaimer|site\s+map)\b", re.IGNORECASE)

def clean_noise():
    conn = psycopg2.connect(DB_DSN)
    with conn.cursor() as cur:
        cur.execute("SELECT id, title FROM jobs;")
        rows = cur.fetchall()
        
        delete_ids = []
        for jid, title in rows:
            if NOISE_NAV_RE.search(title):
                delete_ids.append(jid)
                
        if delete_ids:
            cur.execute("DELETE FROM jobs WHERE id IN %s;", (tuple(delete_ids),))
            conn.commit()
            print(f"Purged {len(delete_ids)} noise/nav records from Postgres jobs database.")
        else:
            print("No noise/nav records found.")
    conn.close()

if __name__ == "__main__":
    clean_noise()
