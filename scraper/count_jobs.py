import psycopg2

def main():
    conn = psycopg2.connect("postgresql://admin:admin@localhost/job_alerts")
    cur = conn.cursor()
    cur.execute("select count(*) from jobs")
    count = cur.fetchone()[0]
    print(f"Total jobs: {count}")
    
    # Also print the last 5 added jobs
    print("\nLast 5 jobs added:")
    cur.execute("select company, title, role_type, location, scraped_at from jobs order by scraped_at desc limit 5")
    for r in cur:
        print(f" - [{r[2]}] {r[1]} @ {r[0]} ({r[3]}) - {r[4]}")

if __name__ == '__main__':
    main()
