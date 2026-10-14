import json
import os
import subprocess

def run_test():
    with open("hr_os_deployment/templates/hardware-resume.tex", 'r', encoding='utf-8') as f:
        template = f.read()
    
    # 1. Tailor Summary
    summary_replacement = r"""\textbf{Holder of 3+ provisional patents.} Pre-final year electrical engineering undergrad specialized in \textbf{GPU Performance Analysis}, \textbf{CUDA Kernel Development}, and \textbf{RISC-V Architecture}. Proven expertise in C/C++ firmware, real-time multi-threading, and hardware-accelerated perception stacks."""
    
    # Simple replacement for test
    tailored = template
    
    # 2. Compile via our module
    input_data = {
        "latex_content": tailored,
        "track": "hardware_systems",
        "company": "NVIDIA",
        "target_country": "China" 
    }
    
    script_path = os.path.abspath("hr_os_deployment/resume_compiler.py")
    
    print("Compiling tailored resume...")
    process = subprocess.run(
        ["python", script_path],
        input=json.dumps(input_data),
        capture_output=True, text=True
    )
    
    print("Compiler Output:", process.stdout)
    if process.stderr:
        print("Compiler Stderr:", process.stderr)

if __name__ == "__main__":
    run_test()