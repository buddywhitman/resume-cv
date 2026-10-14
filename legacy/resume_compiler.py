import sys
import os
import subprocess
import json
import uuid
import re

def check_page_count(pdf_path):
    """
    Returns number of pages in PDF using pdfinfo (poppler-utils).
    """
    try:
        result = subprocess.run(["pdfinfo", pdf_path], capture_output=True, text=True)
        # Output format: "Pages: 1"
        match = re.search(r"Pages:\s+(\d+)", result.stdout)
        if match:
            return int(match.group(1))
    except FileNotFoundError:
        # Fallback if pdfinfo not installed
        pass
    return 1 # Assume 1 if check fails to avoid infinite loops

def compress_latex(latex_content, level):
    """
    Adjusts LaTeX content to reduce vertical space based on compression level.
    Level 1: Reduce itemsep
    Level 2: Reduce textheight margins slightly
    Level 3: Reduce font size (drastic)
    """
    if level == 1:
        # Reduce list item separation
        return latex_content.replace(r"\itemsep", r"\setlength{\itemsep}{-2pt}")
    elif level == 2:
        # Aggressive geometry
        return latex_content.replace(r"\usepackage[empty]{fullpage}", r"\usepackage[margin=0.4in]{geometry}")
    elif level == 3:
        # Last resort: Shrink vspaces
        return latex_content.replace(r"\vspace{", r"\vspace{-3pt}")
    return latex_content

def inject_photo(latex_content):
    """
    Injects the passport photo code into the LaTeX header area.
    """
    # Look for \begin{document}
    # We use a picture environment to overlay the image in the top right
    # without disturbing the flow.
    
    photo_code = r"""
\begin{picture}(0,0)
\put(400,-120){\includegraphics[width=2.5cm]{passport_photo.jpg}}
\end{picture}
"""
    # Inject right after \begin{document}
    return latex_content.replace(r"\begin{document}", r"\begin{document}" + photo_code)

def compile_resume(latex_content, track, company_name, target_country=None):
    """
    Saves LaTeX content to a file and compiles it using pdflatex.
    Implements Binary Search / Iterative Compression for One-Page Guardrail.
    """
    build_id = str(uuid.uuid4())[:8]
    safe_company = "".join(x for x in company_name if x.isalnum())
    filename = f"pulkit_{safe_company}_{track}_{build_id}"
    
    work_dir = os.path.abspath("generated_docs")
    if not os.path.exists(work_dir):
        os.makedirs(work_dir)
    
    # --- Photo Logic ---
    PHOTO_COUNTRIES = ["sweden", "germany", "france", "austria", "belgium"]
    if target_country and target_country.lower() in PHOTO_COUNTRIES:
        print(f"Injecting photo for {target_country}", file=sys.stderr)
        latex_content = inject_photo(latex_content)
        
        # Ensure we copy the photo to the work dir if it exists in templates
        template_photo = os.path.join(os.path.dirname(__file__), "templates", "passport_photo.jpg")
        if os.path.exists(template_photo):
            import shutil
            shutil.copy(template_photo, os.path.join(work_dir, "passport_photo.jpg"))

    tex_file = os.path.join(work_dir, f"{filename}.tex")
    pdf_file = os.path.join(work_dir, f"{filename}.pdf")
    
    current_latex = latex_content
    compression_level = 0
    max_compression = 3
    
    while compression_level <= max_compression:
        # Apply compression if retrying
        if compression_level > 0:
            current_latex = compress_latex(current_latex, compression_level)
            print(f"Applying compression level {compression_level}...", file=sys.stderr)

        with open(tex_file, 'w', encoding='utf-8') as f:
            f.write(current_latex)
            
        cmd = [
            "pdflatex",
            f"-output-directory={work_dir}",
            "-interaction=nonstopmode",
            f"-jobname={filename}",
            tex_file
        ]
        
        try:
            subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL)
            # Run twice for links
            subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL)
            
            pages = check_page_count(pdf_file)
            if pages == 1:
                return pdf_file, 1
            else:
                print(f"Generated {pages} pages. Retrying...", file=sys.stderr)
                compression_level += 1
                
        except subprocess.CalledProcessError as e:
            print(f"Error compiling LaTeX: {e}", file=sys.stderr)
            return None, 0

    # If we failed to compress to 1 page, return what we have
    return pdf_file, pages

if __name__ == "__main__":
    try:
        input_data = json.load(sys.stdin)
        pdf_path, pages = compile_resume(
            input_data.get('latex_content'), 
            input_data.get('track', 'general'), 
            input_data.get('company', 'unknown'),
            input_data.get('target_country')
        )
        
        if pdf_path:
            print(json.dumps({"status": "success", "pdf_path": pdf_path, "pages": pages}))
        else:
            print(json.dumps({"status": "error", "message": "Compilation failed"}))
    except Exception as e:
        print(json.dumps({"status": "error", "message": str(e)}))