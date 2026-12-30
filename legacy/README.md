---
type: note
title: "README"
---

# HR-OS Deployment Bundle

This folder contains the complete "Autonomous Recruitment Engine" ready for deployment on your Ubuntu server.

## Contents

*   **`hr_os_workflow.json`**: The full n8n workflow file. Import this into your n8n instance.
*   **`setup_db.sql`**: PostgreSQL schema initialization script.
*   **`resume_compiler.py`**: Python script for local LaTeX compilation.
*   **`stealth_applicant.py`**: Python script for Stealth Playwright automation.
*   **`requirements.txt`**: Python dependencies.
*   **`templates/`**: Directory containing your Master Resume `.tex` files and Cover Letter template.

## Deployment Instructions (Ubuntu Server)

1.  **Transfer Files:**
    Upload this entire `hr_os_deployment` folder to your server (e.g., `/home/user/hr_os`).

2.  **Install System Dependencies:**
    You need Python 3, PostgreSQL, and a LaTeX distribution.
    ```bash
    sudo apt update
    sudo apt install python3 python3-pip postgresql texlive-full poppler-utils
    ```

3.  **Setup Database:**
    ```bash
    sudo -u postgres psql -f setup_db.sql
    ```
    *Note: Ensure your n8n credentials match the user/password in your Postgres config.*

4.  **Install Python Libraries:**
    ```bash
    pip3 install -r requirements.txt
    playwright install chromium
    playwright install-deps
    ```

5.  **Configure n8n:**
    *   Import `hr_os_workflow.json`.
    *   Update the **Credentials** for Postgres and Google Gemini API in the n8n UI.
    *   Update the **Execute Command** nodes path to point to your scripts:
        *   `python3 /home/user/hr_os/resume_compiler.py`
        *   `python3 /home/user/hr_os/stealth_applicant.py`

6.  **Verify Templates:**
    Ensure `templates/software-resume.tex` and `templates/hardware-resume.tex` are present.

## Testing & Verification

The system includes a test suite to verify individual components and integration flows.

1.  **Run Integration Tests:**
    ```bash
    python3 tests/test_flow.py
    ```
    This verifies:
    *   `skill_optimizer.py` (Regex keyword matching)
    *   `resume_compiler.py` (LaTeX to PDF compilation)
    *   `career_crawler.py` (Autonomous job discovery)

2.  **Verify n8n Flow:**
    *   Use the **Draft Mode** toggle to test the full pipeline without actually submitting applications.
    *   Check the `generated_docs/` folder for the tailored PDFs and the local git repo for commits.

## Operational Logic

*   **Trigger 1 (Manual):** Send a POST request to the webhook URL with `{"url": "JOB_URL"}`.
*   **Trigger 2 (Scheduled):** Automatically runs every 12h.
*   **Trigger 3 (Recursive):** Trigger manually with `{"company_url": "..."}`.

The system will now autonomously Research -> Tailor -> Compile -> Apply -> Track.
