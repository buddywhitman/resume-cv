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
            deleted_seekers = cur.rowcount
            
            cur.execute("""
                DELETE FROM jobs
                WHERE company ILIKE '%Reddit%' AND lower(title) ~ '\\b(built|made|created)\\b.*\\b(tool|app|website|project|script|platform)\\b|\\b(my|our)\\s+new\\s+(app|tool|project)\\b|\\bopen\\s*source\\s+project\\b';
            """)
            deleted_tools = cur.rowcount
            
            conn.commit()
            print(f"✅ Successfully deleted {deleted_seekers} non-employer [FOR HIRE] candidate seeker listings.")
            print(f"✅ Successfully deleted {deleted_tools} 'custom tool showcase' posts.")
        conn.close()
    except Exception as e:
        print(f"Error purging candidate seeker listings: {e}")

if __name__ == "__main__":
    purge_reddit_job_seekers()
