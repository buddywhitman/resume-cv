import subprocess
import json
import os

def test_stealth():
    # Construct full path to script
    script_path = os.path.abspath("hr_os_deployment/stealth_applicant.py")
    # Path to generated resume from previous step
    resume_path = os.path.abspath("generated_docs/pulkit_NVIDIA_hardware_systems_0079028d.pdf")
    
    input_data = {
        "job_url": "https://nvidia.eightfold.ai/careers/job/893392882296",
        "resume_path": resume_path,
        "user_data": {
            "why_us_answer": "I have extensive experience in high-performance computing and performance analysis.",
            "contact": {
                "country": "India",
                "number": "9003037804"
            }
        }
    }
    
    print(f"Running stealth applicant against NVIDIA job...")
    process = subprocess.run(
        ["python", script_path],
        input=json.dumps(input_data),
        capture_output=True, text=True
    )
    
    print("Applicant Output:", process.stdout)
    if process.stderr:
        print("Applicant Stderr:", process.stderr)

if __name__ == "__main__":
    test_stealth()
