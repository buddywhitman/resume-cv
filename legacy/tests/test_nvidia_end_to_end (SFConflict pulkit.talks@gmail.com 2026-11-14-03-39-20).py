import json
import subprocess
import os
import time
from playwright.sync_api import sync_playwright

def run_full_test():
    job_url = "https://nvidia.eightfold.ai/careers/job/893392882296"
    repo_path = os.path.abspath("hr_os_deployment/knowledge_repo.json")
    
    with open(repo_path, 'r') as f:
        repo = json.load(f)
    
    # 1. Extract JD Text
    print(f"Extracting JD from {job_url}...")
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page()
        page.goto(job_url, wait_until="networkidle")
        jd_text = page.locator("body").inner_text()
        browser.close()

    # 2. Optimize Skills (Hardware Track)
    # Construct master_skills from tech_skills in repo (need to handle if structure changed)
    # The repo currently has experiences/projects, not a global skills list.
    # I'll use a representative set for testing.
    master_skills = {
        "Languages": "MISRA C/C++, Rust, Python, Verilog, Assembly, CUDA",
        "Embedded": "RTOS, STM32, Jetson, Yocto, FPGA, AUTOSAR",
        "AI/ML": "PyTorch, TensorRT, YOLO, OpenCV, CUDA Kernels"
    }
    
    print("Running Skill Optimizer...")
    optimizer_input = {"jd_text": jd_text, "master_skills": master_skills}
    script_dir = os.path.abspath("hr_os_deployment")
    
    opt_process = subprocess.run(
        ["python", os.path.join(script_dir, "skill_optimizer.py")],
        input=json.dumps(optimizer_input),
        capture_output=True, text=True
    )
    opt_result = json.loads(opt_process.stdout)
    print(f"Skill Coverage: {opt_result['coverage']:.2%}")

    # 3. Compile Resume
    # For this test, we use the master template but the compiler will inject the China locale logic
    with open(os.path.join(script_dir, "templates/hardware-resume.tex"), 'r', encoding='utf-8') as f:
        latex_content = f.read()
        
    compiler_input = {
        "latex_content": latex_content,
        "track": "hardware_systems",
        "company": "NVIDIA",
        "target_country": "China"
    }
    
    print("Compiling Tailored Resume...")
    comp_process = subprocess.run(
        ["python", os.path.join(script_dir, "resume_compiler.py")],
        input=json.dumps(compiler_input),
        capture_output=True, text=True
    )
    comp_result = json.loads(comp_process.stdout)
    resume_path = comp_result['pdf_path']
    print(f"Resume generated: {resume_path}")

    # 4. Stealth Application (STOP BEFORE SUBMIT)
    print("Initiating Smart Stealth Application...")
    applicant_input = {
        "job_url": job_url,
        "resume_path": resume_path,
        "user_data": {
            "first_name": repo['user_profile']['first_name'],
            "last_name": repo['user_profile']['last_name'],
            "email": repo['user_profile']['email'],
            "phone": repo['user_profile']['phone'],
            "links": repo['user_profile']['links'],
            "address": repo['user_profile']['address'],
            "why_us_answer": "I am an expert in hardware-software co-design and GPU architecture, as evidenced by my RISC-V core and Solar Racing ECU projects."
        }
    }
    
    app_process = subprocess.run(
        ["python", os.path.join(script_dir, "stealth_applicant.py")],
        input=json.dumps(applicant_input),
        capture_output=True, text=True
    )
    
    print("Applicant Final Output:")
    print(app_process.stdout)
    if app_process.stderr:
        print("Applicant Stderr:", app_process.stderr)

if __name__ == "__main__":
    run_full_test()
