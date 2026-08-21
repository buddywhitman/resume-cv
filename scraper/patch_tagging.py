import psycopg2
import sys
import os

# Add the current directory to path so we can import the updated tagger
sys.path.append(os.path.dirname(os.path.abspath(__file__)))
from hierarchical_tagger import tag_job_hierarchical

def patch_db():
    print("Connecting to DB...")
    # Use postgres directly
    conn = psycopg2.connect("postgresql://admin:admin@localhost/job_alerts")
    cur = conn.cursor()
    
    print("Fetching all jobs...")
    cur.execute("SELECT id, title, location FROM jobs;")
    jobs = cur.fetchall()
    
    print(f"Fetched {len(jobs)} jobs. Re-tagging...")
    
    update_query = """
        UPDATE jobs
        SET industry_domain = %s,
            role_type = %s,
            yoe_min = %s,
            grad_year = %s,
            tech_stack = %s
        WHERE id = %s
    """
    
    batch_data = []
    
    for idx, (job_id, title, location) in enumerate(jobs):
        if not title:
            title = ""
        if not location:
            location = ""
            
        tags = tag_job_hierarchical(title, location, "")
        
        batch_data.append((
            tags['primary_domain'],
            tags['exp_level'],
            tags['yoe_min'],
            tags['grad_year'],
            tags['tech_stack'],
            job_id
        ))
        
        if len(batch_data) >= 1000:
            cur.executemany(update_query, batch_data)
            conn.commit()
            batch_data = []
            print(f"Processed {idx + 1} / {len(jobs)}...")
            
    if batch_data:
        cur.executemany(update_query, batch_data)
        conn.commit()
        
    print("Done re-tagging.")
    cur.close()
    conn.close()

if __name__ == '__main__':
    patch_db()
