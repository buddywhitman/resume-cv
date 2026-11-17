import subprocess
import time
import os
import json
import threading
from http.server import HTTPServer, SimpleHTTPRequestHandler

def run_server():
    server_address = ('', 8000)
    httpd = HTTPServer(server_address, SimpleHTTPRequestHandler)
    httpd.serve_forever()

if __name__ == "__main__":
    # Start server in thread
    t = threading.Thread(target=run_server, daemon=True)
    t.start()
    time.sleep(2) # Wait for startup

    # Run stealth applicant
    job_url = "http://localhost:8000/mock_server/job.html"
    resume_path = os.path.abspath("dummy_resume.pdf")
    
    input_data = {
        "job_url": job_url,
        "resume_path": resume_path,
        "user_data": {
            "why_us_answer": "I love mocks."
        }
    }
    
    script_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "stealth_applicant.py")
    
    process = subprocess.run(
        ["python", script_path],
        input=json.dumps(input_data),
        capture_output=True, text=True
    )
    
    print("STDOUT:", process.stdout)
    print("STDERR:", process.stderr)
