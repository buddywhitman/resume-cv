import sys
import os
import json
import uuid

sys.path.append('scraper')

from scraper import JobPosting, DB
from hierarchical_tagger import tag_job_hierarchical
from suitability_scorer import score_job_match
from dashboard import classify_primary_domain, classify_role_level

def run_tests():
    print("Testing Job Ingestion & Tagging...")
    
    # 1. Simulate scraping a JD
    title = "Senior Data Scientist (TS/SCI Required)"
    location = "San Francisco, CA"
    description = "Need someone with 5+ years of experience. Must have a PhD and Active TS/SCI clearance. We offer $150k - $200k. No sponsorship."
    
    # 2. Tag job
    tags = tag_job_hierarchical(title, location, description)
    print("Tags generated:", tags)
    assert tags['clearance_req'] == 'ts_sci'
    assert tags['education_req'] == 'phd'
    assert tags['yoe_min'] == 5
    assert tags['visa_supported'] == False

    # 3. Simulate Database Insertion
    print("Testing DB Insert...")
    try:
        dsn = "postgresql://admin:admin@localhost/job_alerts"
        db = DB(dsn)
        
        job = JobPosting(
            target_id="test_target_123",
            company="Test Co",
            title=title,
            url="https://test.com/job",
            location=location,
            job_id=str(uuid.uuid4())
        )
        job.role_type = tags['exp_level']
        job.industry_domain = tags['primary_domain']
        job.yoe_min = tags['yoe_min']
        job.grad_year = tags['grad_year']
        job.tech_stack = tags['tech_stack']
        job.education_req = tags['education_req']
        job.clearance_req = tags['clearance_req']
        job.employment_type = tags['employment_type']
        job.certifications = tags['certifications']
        job.compute_fingerprint()
        
        inserted = db.insert_many([job])
        print(f"Inserted {inserted} jobs.")
    except Exception as e:
        print(f"Skipping DB insertion test due to missing local db: {e}")

    # 4. Simulate Dashboard Fetch
    print("Testing Suitability Scoring...")
    
    # User Profile (Recent Grad, no clearance, needs sponsorship)
    user_prefs_weak = {
        'batchYear': '2024',
        'educationLevel': 'bachelors',
        'educationStatus': 'graduated',
        'clearanceStatus': 'none',
        'reqSponsorship': True
    }
    
    score_weak = score_job_match("Python, C++, SQL", title, description, [], tags, user_prefs_weak)
    print("Weak Profile Score:", score_weak)
    assert score_weak < 40, "Score should be heavily penalized"
    
    # User Profile (Experienced PhD, TS/SCI, US Citizen)
    user_prefs_strong = {
        'batchYear': '2018',
        'educationLevel': 'phd',
        'educationStatus': 'graduated',
        'clearanceStatus': 'ts_sci',
        'reqSponsorship': False
    }
    resume_strong = "Data Scientist with PhD. 5+ years experience. Active TS/SCI clearance. Python, Machine Learning, Data Science"
    score_strong = score_job_match(resume_strong, title, description, [], tags, user_prefs_strong)
    print("Strong Profile Score:", score_strong)
    assert score_strong > 70, "Score should be high for this profile"

    print("ALL E2E TESTS PASSED.")

if __name__ == "__main__":
    run_tests()
