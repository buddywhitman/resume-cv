import sys
import json
import random
import time
import os
import re
import numpy as np
from playwright.sync_api import sync_playwright

# --- Configuration ---
USER_AGENTS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/119.0.0.0 Safari/537.36",
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
]

PROXY_URL = os.environ.get("PROXY_URL", None)

class SmartFiller:
    def __init__(self, user_data, memory_path="form_memory.json"):
        self.user_data = user_data
        self.memory_path = memory_path
        self.memory = self.load_memory()
        self.vocab = {
            "first_name": ["first name", "given name", "fname"],
            "last_name": ["last name", "family name", "surname", "lname"],
            "email": ["email", "e-mail", "email address"],
            "password": ["password", "create password", "verify password"],
            "phone": ["phone", "mobile", "cell", "contact number"],
            "linkedin": ["linkedin", "linkedin profile"],
            "github": ["github", "github profile"],
            "portfolio": ["portfolio", "website", "personal site"],
            "address": ["address", "street"],
            "city": ["city", "town"],
            "zip": ["zip", "postal code", "pincode"],
            "current_company": ["current company", "employer"],
            "school": ["school", "university", "college", "institution"]
        }

    def load_memory(self):
        if os.path.exists(self.memory_path):
            with open(self.memory_path, 'r') as f:
                return json.load(f)
        return {}

    def get_value_for_label(self, label_text):
        label_clean = label_text.lower().strip()
        if label_clean in self.memory:
            return self.extract_data(self.memory[label_clean])
        for key, keywords in self.vocab.items():
            for kw in keywords:
                if kw in label_clean:
                    return self.extract_data(key)
        return None

    def extract_data(self, key):
        if key == "first_name": return self.user_data.get('first_name')
        if key == "last_name": return self.user_data.get('last_name')
        if key == "email": return self.user_data.get('email')
        if key == "password": return "SecurePass123!" 
        if key == "phone": return self.user_data.get('phone') or self.user_data.get('contact', {}).get('number')
        if key == "linkedin": return self.user_data.get('links', {}).get('linkedin')
        if key == "github": return self.user_data.get('links', {}).get('github')
        if key == "portfolio": return self.user_data.get('links', {}).get('portfolio')
        if key == "address": return self.user_data.get('address', {}).get('line1')
        if key == "city": return self.user_data.get('address', {}).get('city')
        if key == "zip": return self.user_data.get('address', {}).get('zip')
        return None

class AccountManager:
    def __init__(self, user_data):
        self.user_data = user_data
    
    def handle_workday_login(self, page):
        print("Checking for Workday Login/Create Account...", file=sys.stderr)
        create_btn = page.locator("button:has-text('Create Account')").first
        if create_btn.is_visible():
            create_btn.click()
            time.sleep(3)
            page.fill("input[data-automation-id='email']", self.user_data.get('email'))
            page.fill("input[data-automation-id='password']", "SecurePass123!@#")
            page.fill("input[data-automation-id='verifyPassword']", "SecurePass123!@#")
            checkbox = page.locator("input[type='checkbox']").first
            if checkbox.is_visible(): checkbox.check()
            page.click("button[data-automation-id='createAccountButton']")
            time.sleep(5)
            return "account_created"
        email_input = page.locator("input[data-automation-id='email']").first
        if email_input.is_visible():
            email_input.fill(self.user_data.get('email'))
            page.fill("input[data-automation-id='password']", "SecurePass123!@#")
            page.click("button[data-automation-id='signInSubmitButton']")
            time.sleep(5)
            return "logged_in"
        return "no_login_detected"

class ATSStealthApplicant:
    def __init__(self, headless=True):
        self.headless = headless
        self.strategies = {
            "workday": self.handle_workday,
            "greenhouse": self.handle_greenhouse,
            "lever": self.handle_lever,
            "eightfold": self.handle_eightfold,
            "unknown": self.handle_heuristic
        }

    def human_scroll(self, page):
        try:
            total_height = page.evaluate("document.body.scrollHeight")
            current = 0
            while current < total_height:
                amt = random.randint(300, 700)
                current += amt
                page.evaluate(f"window.scrollTo({{top: {current}, behavior: 'smooth'}})")
                time.sleep(random.uniform(0.5, 1.5))
        except: pass

    def smart_fill(self, page, filler):
        inputs = page.locator("input:not([type='hidden']), textarea, select").all()
        for inp in inputs:
            try:
                if not inp.is_visible(): continue
                label_text = ""
                input_id = inp.get_attribute("id")
                if input_id:
                    label_elem = page.locator(f"label[for='{input_id}']").first
                    if label_elem.count() > 0: label_text = label_elem.inner_text()
                if not label_text: label_text = inp.get_attribute("aria-label") or inp.get_attribute("placeholder") or inp.get_attribute("name") or ""
                value = filler.get_value_for_label(label_text)
                if value:
                    inp.fill(str(value))
            except: pass

    def handle_workday(self, page, resume_path, user_data):
        acct_mgr = AccountManager(user_data)
        filler = SmartFiller(user_data)
        apply_btn = page.locator("[data-automation-id='applyButton']").first
        if apply_btn.is_visible():
            apply_btn.click()
            time.sleep(3)
        status = acct_mgr.handle_workday_login(page)
        try:
            upload_zone = page.locator("[data-automation-id='file-upload-input-ref']").first
            if upload_zone.count() == 0:
                upload_zone = page.locator("input[type='file']").first
            if upload_zone.count() > 0:
                upload_zone.set_input_files(resume_path)
                print("Uploaded to Workday.", file=sys.stderr)
                time.sleep(5)
                return "uploaded"
        except: pass
        return "workday_processed"

    def handle_greenhouse(self, page, resume_path, user_data):
        page.set_input_files("input[type='file']", resume_path)
        self.smart_fill(page, SmartFiller(user_data))
        return "uploaded"

    def handle_lever(self, page, resume_path, user_data):
        page.set_input_files("input[type='file']", resume_path)
        self.smart_fill(page, SmartFiller(user_data))
        return "uploaded"

    def handle_eightfold(self, page, resume_path, user_data):
        page.set_input_files("input[type='file']", resume_path)
        return "uploaded"

    def handle_heuristic(self, page, resume_path, user_data):
        filler = SmartFiller(user_data)
        if page.locator("input[type='file']").count() == 0:
            for kw in ["Apply", "Submit Application"]:
                btn = page.get_by_text(kw).first
                if btn.is_visible():
                    btn.click()
                    time.sleep(2)
                    break
        file_inputs = page.locator("input[type='file']").all()
        if not file_inputs: return "failed_heuristic"
        file_inputs[0].set_input_files(resume_path)
        self.smart_fill(page, filler)
        return "uploaded_heuristic"

    def detect_ats(self, url):
        url = url.lower()
        if "eightfold.ai" in url: return "eightfold"
        if "greenhouse.io" in url: return "greenhouse"
        if "lever.co" in url: return "lever"
        if "myworkdayjobs.com" in url: return "workday"
        return "unknown"

    def apply(self, job_url, resume_path, user_data, retries=3):
        ws_url = os.environ.get("AGY_BROWSER_WS_URL")
        with sync_playwright() as p:
            if ws_url:
                print(f"Connecting to browser CDP: {ws_url}", file=sys.stderr)
                browser = p.chromium.connect_over_cdp(ws_url)
                context = browser.contexts[0]
                
                # Open a new tab in the user's browser
                print("Opening a new tab for application...", file=sys.stderr)
                # Find a page to run window.open
                page0 = context.pages[0]
                page0.evaluate("window.open('about:blank')")
                time.sleep(2)
                page = context.pages[-1]
            else:
                print("Launching standalone browser...", file=sys.stderr)
                launch_args = {
                    "headless": self.headless,
                    "args": ['--disable-blink-features=AutomationControlled']
                }
                if PROXY_URL:
                    print(f"Using Proxy: {PROXY_URL}", file=sys.stderr)
                    launch_args["proxy"] = {"server": PROXY_URL}
                browser = p.chromium.launch(**launch_args)
                context = browser.new_context(user_agent=random.choice(USER_AGENTS))
                page = context.new_page()

            for attempt in range(retries):
                try:
                    if attempt > 0:
                        page.goto(job_url, wait_until="networkidle", timeout=60000)
                    else:
                        print(f"Navigating to {job_url}...", file=sys.stderr)
                        page.goto(job_url, wait_until="networkidle", timeout=60000)
                    
                    ats = self.detect_ats(job_url)
                    strategy = self.strategies.get(ats, self.strategies["unknown"])
                    res = strategy(page, resume_path, user_data)
                    
                    # If we connected via CDP, do NOT close the browser or page
                    # so the user can review and manually submit
                    if not ws_url:
                        browser.close()
                    return {"status": "success", "action": res}
                except Exception as e:
                    print(f"Attempt {attempt+1} error: {e}", file=sys.stderr)
                    time.sleep(2)
            if not ws_url:
                browser.close()
            return {"status": "error", "message": "Max retries exceeded"}

if __name__ == "__main__":
    try:
        data = json.load(sys.stdin)
        app = ATSStealthApplicant(headless=True)
        result = app.apply(data['job_url'], data['resume_path'], data.get('user_data', {}))
        print(json.dumps(result))
    except Exception as e:
        print(json.dumps({"status": "error", "message": str(e)}))