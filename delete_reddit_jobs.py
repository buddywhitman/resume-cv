import os
import psycopg2

DB_DSN = os.getenv("DATABASE_URL", "postgresql://admin:admin@localhost/job_alerts")

def delete_reddit_jobs():
    print("Deleting Reddit jobs...")
    try:
        conn = psycopg2.connect(DB_DSN)
        with conn.cursor() as cur:
            cur.execute("DELETE FROM jobs WHERE company ILIKE '%Reddit%';")
            deleted = cur.rowcount
            conn.commit()
            print(f"Deleted {deleted} Reddit jobs.")
        conn.close()
    except Exception as e:
        print(f"Error: {e}")

if __name__ == "__main__":
    delete_reddit_jobs()
