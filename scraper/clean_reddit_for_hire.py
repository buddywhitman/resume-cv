import os
import psycopg2

DB_DSN = os.getenv("DATABASE_URL", "postgresql://localhost/job_alerts")

def purge_reddit_job_seekers():
    print("Purging candidate job seeker [FOR HIRE] listings from database...")
    try:
        conn = psycopg2.connect(DB_DSN)
        with conn.cursor() as cur:
            cur.execute("""
                DELETE FROM jobs
                WHERE lower(title) ~ '(\\[|\\b)(for[\\s\\-_]*hire|seeking[\\s\\-_]*(a\\s+)?(job|work)|looking[\\s\\-_]*for[\\s\\-_]*(a\\s+)?(job|work)|available[\\s\\-_]*for[\\s\\-_]*hire|hire[\\s\\-_]*me|resume[\\s\\-_]*review)(\\]|\\b)';
            """)
            deleted = cur.rowcount
            conn.commit()
            print(f"✅ Successfully deleted {deleted} non-employer [FOR HIRE] candidate seeker listings.")
        conn.close()
    except Exception as e:
        print(f"Error purging candidate seeker listings: {e}")

if __name__ == "__main__":
    purge_reddit_job_seekers()
