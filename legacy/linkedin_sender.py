import os
import sys
import time
import random
import urllib.parse
import re
import json
import google.generativeai as genai
from bs4 import BeautifulSoup
from playwright.sync_api import sync_playwright
from db_manager import DatabaseManager

GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY")
if GEMINI_API_KEY:
    genai.configure(api_key=GEMINI_API_KEY)

def generate_connection_note(contact_name, contact_role, company_name):
    """
    Generates a personalized connection request note (< 200 chars) using Gemini.
    """
    if not GEMINI_API_KEY:
        # Fallback template
        first_name = contact_name.split()[0]
        return f"Hi {first_name}, I'm Pulkit, a pre-final year EEE undergrad at Manipal. I've built low-level control systems & deployed edge AI models. Love your work at {company_name} and would love to connect!"

    try:
        model = genai.GenerativeModel('gemini-2.0-flash')
        prompt = f"""
Draft a LinkedIn connection request note to {contact_name}, who is a {contact_role} at {company_name}.
The candidate is Pulkit Kumar, a B.Tech EEE undergrad at Manipal Institute of Technology (India).
Key high-signal achievements:
- 1st-author paper in Springer Q1 Scientific Reports, 1 paper in IEEE VTC A* (stochastic control).
- 3 mechatronics/EV patents filed (instrument cluster, telemetry).
- Built safety-critical FreeRTOS mechatronics control stack on STM32 in C/C++ (80k+ lines).
- Developed ASIC/FPGA high-speed CAN/I2C controllers (Verilog, Virtex 7).

The note MUST be highly personalized, professional, and STRICTLY under 200 characters (including spaces). 
Do NOT include quotes, placeholders, or explanations. Keep it natural and deniable.
"""
        response = model.generate_content(prompt)
        note = response.text.strip().replace('"', '')
        if len(note) > 195:
            note = note[:192] + "..."
        return note
    except Exception as e:
        print(f"Error generating note via Gemini: {e}", file=sys.stderr)
        first_name = contact_name.split()[0]
        return f"Hi {first_name}, I'm Pulkit, a pre-final year EEE undergrad at Manipal. I've built low-level control systems & deployed edge AI models. Love your work at {company_name} and would love to connect!"

def generate_first_degree_dm(contact_name, contact_role, company_name):
    """
    Generates a personalized, concise DM for a 1st degree connection.
    """
    if not GEMINI_API_KEY:
        first_name = contact_name.split()[0]
        return (
            f"Hi {first_name}, hope you are doing well! I'm Pulkit, an EEE undergrad at Manipal. "
            f"We are connected here. I've built low-level control systems (STM32, FreeRTOS), filed 3 mechatronics patents, and co-authored a Q1 paper in Scientific Reports. "
            f"I recently applied for an engineering internship at {company_name} and would love to chat briefly or ask for a referral if possible. Thanks!"
        )

    try:
        model = genai.GenerativeModel('gemini-2.0-flash')
        prompt = f"""
Draft a short LinkedIn message to {contact_name}, who is a {contact_role} at {company_name}, and who is ALREADY in my 1st-degree network.
The candidate is Pulkit Kumar, a pre-final year EEE B.Tech at Manipal.
Core Achievements to highlight:
- 1st-author Q1 Scientific Reports paper (multimodal autonomic regulation), IEEE VTC paper (stochastic receding horizon control).
- 3 mechatronics/EV patents filed.
- Developed 80k+ lines of safety-critical mechatronics control code in C/C++ on FreeRTOS for solar racing EV.
- ASIC/FPGA design intern at CoreEL (Verilog high-speed CAN/I2C controllers).

The message must be highly professional, high-signal, and STRICTLY under 400 characters. Keep it warm, since we are already connected.
Ask politely for a referral or direct role/chat for engineering/internship roles.
Do NOT include quotes, placeholders, or explanations. Keep it natural and direct.
"""
        response = model.generate_content(prompt)
        msg = response.text.strip().replace('"', '')
        if len(msg) > 390:
            msg = msg[:387] + "..."
        return msg
    except Exception as e:
        print(f"Error generating 1st degree DM: {e}", file=sys.stderr)
        first_name = contact_name.split()[0]
        return (
            f"Hi {first_name}, hope you are doing well! I'm Pulkit, an EEE undergrad at Manipal. "
            f"We are connected here. I've built low-level control systems (STM32, FreeRTOS), filed 3 mechatronics patents, and co-authored a Q1 paper in Scientific Reports. "
            f"I recently applied for an engineering internship at {company_name} and would love to chat briefly or ask for a referral if possible. Thanks!"
        )

def is_matching_company(role_text, company_name):
    if not role_text:
        return False
    role_lower = role_text.lower()
    comp_lower = company_name.lower()
    
    if comp_lower not in role_lower:
        return False
        
    # Check for ex- or former markers
    ex_patterns = [
        r"ex[- ]" + re.escape(comp_lower),
        r"former\s+" + re.escape(comp_lower),
        r"previously\s+at\s+" + re.escape(comp_lower),
        r"prev\.\s+" + re.escape(comp_lower)
    ]
    
    for pattern in ex_patterns:
        if re.search(pattern, role_lower):
            return False
            
    # Check for skill-list patterns: if company is listed alongside multiple common technologies.
    parts = [p.strip() for p in re.split(r"[|\-·,/]", role_lower) if p.strip()]
    common_skills = {
        "react", "node", "javascript", "js", "python", "java", "c++", "c#", "aws", "docker", 
        "kubernetes", "django", "flask", "html", "css", "sql", "nosql", "mongodb", "postgres", 
        "git", "graphql", "rest", "api", "typescript", "ts", "gcp", "azure", "cloud", "ci/cd", 
        "devops", "terraform", "redux", "vue", "angular", "spring", "microservices", "system design",
        "llm", "llms", "voice ai", "ai", "ml", "nlp", "vision", "automation", "agentic", "agents",
        "chatgpt", "openai", "langchain", "llamaindex", "fastapi", "pytorch", "tensorflow"
    }
    
    has_other_skills = False
    for p in parts:
        if p == comp_lower:
            continue
        if p in common_skills or any(skill in p for skill in ["react", "node", "aws", "docker", "kubernetes"]):
            has_other_skills = True
            
    # Check if there's a strong indicator of employment, e.g. "at company", "@ company"
    has_employment_indicator = False
    for p in parts:
        if comp_lower in p:
            if re.search(r"\b(at|@|in|for|of)\s+" + re.escape(comp_lower), p):
                has_employment_indicator = True
                
    # If other skills are listed and no employment indicator for this company, reject
    if has_other_skills and not has_employment_indicator:
        # Check if they are currently employed at another company (e.g. "at other_company")
        if re.search(r"\b(at|@)\s+([a-z0-9]+)", role_lower):
            other_employers = re.findall(r"\b(at|@)\s+([a-z0-9]+)", role_lower)
            for emp in other_employers:
                if emp[1] != comp_lower and emp[1] not in common_skills:
                    return False
        return False
        
    return True

def resolve_linkedin_company(page, company_name, db=None):
    """
    Resolves the LinkedIn handle and numeric Company ID for a given company name.
    Checks database cache first.
    """
    if db:
        try:
            row = db.query_one(
                "SELECT linkedin_handle, linkedin_company_id FROM company_intelligence WHERE name = ?",
                (company_name,)
            )
            if row and row[0] and row[1]:
                print(f"Loaded cached LinkedIn company: handle='{row[0]}', id='{row[1]}'", file=sys.stderr)
                return row[0], row[1]
        except Exception as e:
            print(f"Error checking cache: {e}", file=sys.stderr)
            
    # Try custom overrides first
    overrides = {
        "plivo": "plivo-inc",
        "nvidia": "nvidia",
        "google": "google",
        "razorpay": "razorpay",
        "meta": "meta",
        "apple": "apple",
        "netflix": "netflix",
        "amazon": "amazon-web-services"
    }
    
    handle = overrides.get(company_name.lower())
    
    # If not in overrides, ask Gemini or fallback
    if not handle and GEMINI_API_KEY:
        try:
            model = genai.GenerativeModel('gemini-2.0-flash')
            prompt = f"What is the official LinkedIn company page handle (the part after linkedin.com/company/) for '{company_name}'? E.g., for Google it is 'google', for Plivo it is 'plivo-inc'. Return ONLY the handle or 'None'. Do not output markdown or explanation."
            response = model.generate_content(prompt)
            pred = response.text.strip().replace('"', '').replace("'", "")
            if pred and pred.lower() != "none" and "/" not in pred:
                handle = pred
                print(f"Gemini predicted LinkedIn handle for '{company_name}': {handle}", file=sys.stderr)
        except Exception as e:
            print(f"Error getting handle from Gemini: {e}", file=sys.stderr)
            
    if not handle:
        handle = company_name.lower().replace(" ", "-")
        print(f"Falling back to default handle for '{company_name}': {handle}", file=sys.stderr)
        
    company_id = None
    url = f"https://www.linkedin.com/company/{handle}/"
    print(f"Navigating to company page: {url}", file=sys.stderr)
    try:
        page.goto(url, wait_until="domcontentloaded")
        time.sleep(3)
        
        html = page.content()
        
        # Search for different URN patterns in the page content
        match = re.search(r"urn:li:fsd_company:(\d+)", html)
        if match:
            company_id = match.group(1)
        else:
            match = re.search(r"urn:li:company:(\d+)", html)
            if match:
                company_id = match.group(1)
                
        # Click People link or navigate to /people/ tab if ID not found directly
        if not company_id:
            print("Company ID not found in main HTML. Navigating to /people/ tab...", file=sys.stderr)
            page.goto(f"https://www.linkedin.com/company/{handle}/people/", wait_until="domcontentloaded")
            time.sleep(4)
            new_url = page.url
            match = re.search(r"currentCompany=%5B%22(\d+)%22%5D", new_url)
            if match:
                company_id = match.group(1)
            else:
                match = re.search(r"facetCurrentCompany=%5B%22(\d+)%22%5D", new_url)
                if match:
                    company_id = match.group(1)
                    
        if not company_id:
            match = re.search(r"currentCompany=%5B%22(\d+)%22%5D", html)
            if match:
                company_id = match.group(1)
                
    except Exception as e:
        print(f"Error navigating/resolving company page for {handle}: {e}", file=sys.stderr)
        
    if handle and company_id:
        print(f"Successfully resolved company: handle='{handle}', id='{company_id}'", file=sys.stderr)
        if db:
            try:
                db.execute(
                    "UPDATE company_intelligence SET linkedin_handle = ?, linkedin_company_id = ? WHERE name = ?",
                    (handle, company_id, company_name)
                )
                print("Cached resolved values in database.", file=sys.stderr)
            except Exception as e:
                print(f"Error updating cache: {e}", file=sys.stderr)
        return handle, company_id
        
    return handle, None


def find_first_degree_connections(page, company_name, db=None):
    """
    Searches for 1st-degree connections at the company.
    """
    print(f"Searching LinkedIn for existing 1st-degree connections at {company_name}...", file=sys.stderr)
    
    # Try resolving company ID first
    handle, company_id = resolve_linkedin_company(page, company_name, db)
    if company_id:
        search_url = f"https://www.linkedin.com/search/results/people/?network=%5B%22F%22%5D&currentCompany=%5B%22{company_id}%22%5D&origin=FACETED_SEARCH"
    else:
        encoded_company = urllib.parse.quote(company_name)
        search_url = f"https://www.linkedin.com/search/results/people/?network=%5B%22F%22%5D&keywords={encoded_company}&origin=FACETED_SEARCH"
        
    page.goto(search_url, wait_until="domcontentloaded")
    time.sleep(5)
    
    html_content = page.content()
    soup = BeautifulSoup(html_content, "html.parser")
    profiles = []
    seen_urls = set()
    
    a_tags = soup.find_all("a")
    for a in a_tags:
        href = a.get("href")
        if not href or "/in/" not in href:
            continue
            
        profile_url = href.split("?")[0].rstrip("/")
        if profile_url in seen_urls:
            continue
            
        text = a.get_text(separator=" ").strip()
        text_clean = " ".join(text.split())
        
        # Check if this card text contains 1st degree marker or Message button text
        if any(marker in text_clean for marker in ["1st", "Message", "•"]):
            name = ""
            role = ""
            
            match = re.search(r"^(.*?)(?:•|)?\s*(?:1st)\s*(.*)$", text_clean)
            if match:
                name = match.group(1).strip()
                rest = match.group(2).strip()
                role_match = re.split(r"(?:Bengaluru|Hyderabad|Mumbai|India|Message|Connect)", rest, flags=re.IGNORECASE)
                if role_match:
                    role = role_match[0].strip()
            
            if not name or len(name) > 50:
                words = text_clean.split()
                if len(words) >= 2:
                    name = " ".join(words[:2])
                role = "Engineering Professional"
                
            if not is_matching_company(role, company_name):
                print(f"Skipping 1st-degree connection {name} because role '{role}' does not match current employee criteria for '{company_name}'", file=sys.stderr)
                continue
                
            seen_urls.add(profile_url)
            profiles.append({
                "name": name,
                "role": role if role else "Engineering Professional",
                "profile_url": profile_url,
                "degree": "1st"
            })
            
    print(f"Heuristically extracted {len(profiles)} 1st-degree connections at {company_name}.", file=sys.stderr)
    return profiles

def _search_and_parse_profiles(page, query, company_name, company_id=None):
    encoded_query = urllib.parse.quote(query)
    if company_id:
        search_url = f"https://www.linkedin.com/search/results/people/?currentCompany=%5B%22{company_id}%22%5D&keywords={encoded_query}&origin=FACETED_SEARCH"
    else:
        search_url = f"https://www.linkedin.com/search/results/people/?keywords={encoded_query}&origin=GLOBAL_SEARCH_HEADER"
    
    try:
        page.goto(search_url, wait_until="domcontentloaded")
    except Exception as e:
        print(f"Search navigation error: {e}", file=sys.stderr)
        return []
        
    time.sleep(5)
    
    html_content = page.content()
    soup = BeautifulSoup(html_content, "html.parser")
    profiles = []
    seen_urls = set()
    
    a_tags = soup.find_all("a")
    for a in a_tags:
        href = a.get("href")
        if not href or "/in/" not in href:
            continue
            
        profile_url = href.split("?")[0].rstrip("/")
        if profile_url in seen_urls:
            continue
            
        text = a.get_text(separator=" ").strip()
        text_clean = " ".join(text.split())
        
        if any(marker in text_clean for marker in ["Connect", "2nd", "3rd", "•"]):
            name = ""
            role = ""
            
            match = re.search(r"^(.*?)(?:•|)?\s*(?:2nd|3rd\+?)\s*(.*)$", text_clean)
            if match:
                name = match.group(1).strip()
                rest = match.group(2).strip()
                role_match = re.split(r"(?:Bengaluru|Hyderabad|Mumbai|India|Connect)", rest, flags=re.IGNORECASE)
                if role_match:
                    role = role_match[0].strip()
            
            if not name or len(name) > 50:
                words = text_clean.split()
                if len(words) >= 2:
                    name = " ".join(words[:2])
                role = "Engineering Leader"
                
            if not is_matching_company(role, company_name):
                print(f"Skipping 2nd/3rd degree connection {name} because role '{role}' does not match current employee criteria for '{company_name}'", file=sys.stderr)
                continue
                
            seen_urls.add(profile_url)
            profiles.append({
                "name": name,
                "role": role if role else "Engineering Leader",
                "profile_url": profile_url,
                "degree": "2nd/3rd"
            })
            
    print(f"Heuristically extracted {len(profiles)} 2nd/3rd degree profiles for query: '{query}'", file=sys.stderr)
    return profiles

def find_targeted_hiring_managers(page, company_name, track, db=None):
    """
    Searches LinkedIn for hiring managers/tech leads matching the specific track keywords.
    """
    print(f"Searching LinkedIn for targeted 2nd/3rd degree contacts at {company_name} ({track})...", file=sys.stderr)
    
    # Try resolving company ID first
    handle, company_id = resolve_linkedin_company(page, company_name, db)
    
    if track == "hardware_systems":
        query_role = '"SoC" OR "ASIC" OR "Silicon" OR "Hardware" OR "FPGA" OR "Mechatronics"'
    else:
        query_role = '"Embedded" OR "Firmware" OR "RTOS" OR "Android Kernel" OR "Edge AI" OR "Systems"'
        
    if company_id:
        # Search using company ID filter
        query = f'({query_role}) ("Manager" OR "Lead" OR "Director")'
        profiles = _search_and_parse_profiles(page, query, company_name, company_id)
        
        if not profiles:
            print("No specific targeted profiles found. Falling back to general Software/Engineering manager query...", file=sys.stderr)
            query = '("Engineering Manager" OR "Tech Lead" OR "Director of Engineering" OR "Engineering Director" OR "Software Manager")'
            profiles = _search_and_parse_profiles(page, query, company_name, company_id)
    else:
        # Fallback to text query search
        query = f'{company_name} ({query_role}) ("Manager" OR "Lead" OR "Director")'
        profiles = _search_and_parse_profiles(page, query, company_name)
        
        if not profiles:
            print("No specific targeted profiles found. Falling back to general Software/Engineering manager query...", file=sys.stderr)
            query = f'{company_name} ("Engineering Manager" OR "Tech Lead" OR "Director of Engineering" OR "Engineering Director" OR "Software Manager")'
            profiles = _search_and_parse_profiles(page, query, company_name)
        
    return profiles

def rank_profiles_with_gemini(profiles, track, company_name):
    """
    Uses Gemini to rank and filter the top most relevant senior profiles matching the track.
    Falls back to keyword scoring if Gemini fails or is unavailable.
    """
    if not profiles:
        return []
        
    def fallback_rank():
        scored = []
        for p in profiles:
            score = 0
            role_lower = p["role"].lower()
            keywords = ["manager", "lead", "director", "head", "principal", "chief", "vp"]
            if track == "hardware_systems":
                keywords += ["soc", "asic", "silicon", "hardware", "fpga", "embedded", "ic", "rtl", "vlsi", "mechatronics"]
            else:
                keywords += ["embedded", "firmware", "kernel", "rtos", "operating system", "systems", "edge ai", "robotics", "jetson", "automotive", "telemetry"]
                
            for kw in keywords:
                if kw in role_lower:
                    score += 2
            scored.append((score, p))
        scored.sort(key=lambda x: x[0], reverse=True)
        return [x[1] for x in scored[:5]]

    if not GEMINI_API_KEY:
        return fallback_rank()

    try:
        model = genai.GenerativeModel('gemini-2.0-flash')
        profiles_str = ""
        for idx, p in enumerate(profiles):
            profiles_str += f"{idx}. Name: {p['name']}, Role: {p['role']}, URL: {p['profile_url']}\n"
            
        prompt = f"""
Candidate Profile Summary:
Pulkit Kumar, pre-final year EEE B.Tech at Manipal.
Core Competencies & Achievements:
1. Low-level embedded systems & mechatronics control (80k+ lines of STM32 C/C++, FreeRTOS mechatronics control for solar EV).
2. SoC design & FPGA prototyping (Verilog CAN/I2C controllers, Virtex 7, ASIC flow - STA, logic synthesis, bringup).
3. Machine Learning & Applied AI (Q1 Scientific Reports paper on multimodal biofeedback, IEEE VTC paper on receding horizon solar racing control, LiveKit voice AI, n8n RAG).
4. Patents filed: mechatronics control, EV mechatronics, robotic mechatronics.

Target Track: {track}
Target Company: {company_name}

Here is a list of LinkedIn profiles found:
{profiles_str}

CRITICAL REQUIREMENT:
1. You MUST reject any profile where the person does NOT currently work at '{company_name}'.
2. Verify if the company name '{company_name}' in the role/headline is just listed as a skill (e.g., 'React | Node | {company_name}') or if they are ex-employees (e.g., 'Ex-{company_name}', 'formerly at {company_name}'). Such profiles MUST be rejected.
3. Reject any profile where the headline clearly shows another current employer (e.g., 'Tech Lead @ LVX' is employed at LVX, not '{company_name}').
4. The person must be a senior engineering leader (Engineering Managers, Tech Leads, Directors, Architects, Principal/Staff/Senior Engineers) who would be impressed by the candidate's low-level systems/Edge AI research profile.

Analyze the profiles and select the top 3 most relevant senior professionals who currently work at '{company_name}' and meet all requirements above.
Return the selected profile indices as a JSON list, e.g. [1, 4, 2]. Return ONLY the JSON list. Do not include markdown or explanations.
"""
        response = model.generate_content(prompt)
        text = response.text.strip()
        match = re.search(r"\[\s*\d+\s*(?:,\s*\d+\s*)*\]", text)
        if match:
            indices = json.loads(match.group(0))
            selected = []
            for idx in indices:
                if 0 <= idx < len(profiles):
                    selected.append(profiles[idx])
            return selected
    except Exception as e:
        print(f"Error ranking profiles via Gemini: {e}", file=sys.stderr)
        
    return fallback_rank()

def send_dm_to_profile(page, name, profile_url, message_content):
    """
    Navigates to a 1st degree connection profile and sends a direct message.
    """
    print(f"Navigating to 1st degree profile: {profile_url}", file=sys.stderr)
    page.goto(profile_url, wait_until="domcontentloaded")
    time.sleep(4)
    
    first_name = name.split()[0]
    
    top_card = page.locator("section.pv-top-card, div.pv-top-card-layout, main section").first
    msg_btn = None
    locators = [
        top_card.locator(f"button[aria-label^='Message {name}']"),
        top_card.locator(f"button[aria-label^='Message {first_name}']"),
        top_card.locator(f"a[aria-label^='Message {name}']"),
        top_card.locator("button").filter(has_text=re.compile(r"^\s*Message\s*$", re.IGNORECASE)),
        top_card.locator("a").filter(has_text=re.compile(r"^\s*Message\s*$", re.IGNORECASE))
    ]
    
    for loc in locators:
        try:
            all_elems = loc.all()
            for elem in all_elems:
                if elem.is_visible():
                    msg_btn = elem
                    break
            if msg_btn:
                break
        except:
            pass
            
    if not msg_btn:
        print("Message button not found on profile card. Looking in 'More' dropdown...", file=sys.stderr)
        more_btn = None
        buttons = top_card.locator("button").all()
        for btn in buttons:
            try:
                if btn.is_visible():
                    text = btn.inner_text().lower().strip()
                    if text == "more" or "ellipsis" in (btn.get_attribute("class") or ""):
                        more_btn = btn
                        break
            except:
                pass
        if more_btn:
            more_btn.click(force=True)
            time.sleep(2)
            msg_option = page.locator(".artdeco-dropdown__content div[role='button']:has-text('Message'), .artdeco-dropdown__content span:has-text('Message'), .artdeco-dropdown__content li:has-text('Message')").first
            if msg_option.is_visible():
                msg_btn = msg_option
                
    if not msg_btn or not msg_btn.is_visible():
        print("Failed to locate Message button.", file=sys.stderr)
        return False
        
    print("Clicking Message button...", file=sys.stderr)
    msg_btn.click(force=True)
    time.sleep(3)
    
    # Try finding the chat window/bubble containing the first name to prevent wrong person messaging
    first_name = name.split()[0]
    chat_box = None
    send_btn = None
    
    bubble_locators = [
        page.locator("section").filter(has=page.locator(f"h3:has-text('{first_name}'), h4:has-text('{first_name}'), .msg-overlay-bubble-header__title:has-text('{first_name}')")),
        page.locator("div").filter(has=page.locator(f"h3:has-text('{first_name}'), h4:has-text('{first_name}'), .msg-overlay-bubble-header__title:has-text('{first_name}')")),
        page.locator("[role='dialog']").filter(has_text=first_name),
        page.locator(".msg-overlay-conversation-bubble").filter(has_text=first_name)
    ]
    
    for bubble in bubble_locators:
        try:
            if bubble.count() > 0 and bubble.first.is_visible():
                print(f"Scoping chat to bubble containing '{first_name}'", file=sys.stderr)
                chat_box = bubble.first.locator("div[role='textbox'], textarea[name='message'], .msg-form__contenteditable").first
                send_btn = bubble.first.locator("button[type='submit']:has-text('Send'), .msg-form__send-button").first
                if chat_box.is_visible():
                    break
        except Exception:
            pass
            
    if not chat_box or not chat_box.is_visible():
        # Fallback to global first available
        print("Warning: Specific chat bubble not found. Using global first chat elements.", file=sys.stderr)
        chat_box = page.locator("div[role='textbox'], textarea[name='message'], .msg-form__contenteditable").first
        send_btn = page.locator("button[type='submit']:has-text('Send'), .msg-form__send-button").first
        
    if chat_box and chat_box.is_visible():
        chat_box.click(force=True)
        chat_box.fill(message_content)
        time.sleep(1.5)
        
        if send_btn and send_btn.is_visible():
            send_btn.click(force=True)
            print(f"DM sent successfully to {name}!", file=sys.stderr)
            time.sleep(3)
            return True
            
    print("Failed to locate active chat textbox or send button.", file=sys.stderr)
    return False

def send_connection_request(page, profile_url, note_text, contact_name):
    """
    Navigates to a LinkedIn profile and attempts to send a connection request with note_text.
    """
    print(f"Navigating to profile: {profile_url}", file=sys.stderr)
    try:
        page.goto(profile_url, wait_until="domcontentloaded")
    except Exception as e:
        print(f"Navigation error for {contact_name}: {e}. Retrying with longer timeout...", file=sys.stderr)
        time.sleep(5)
        page.goto(profile_url, wait_until="domcontentloaded", timeout=60000)
        
    time.sleep(4)
    
    first_name = contact_name.split()[0]
    top_card = page.locator("section.pv-top-card, div.pv-top-card-layout, main section").first
    connect_btn = None
    
    locators = [
        top_card.locator(f"button[aria-label*='{contact_name}'][aria-label*='connect']"),
        top_card.locator(f"button[aria-label*='{first_name}'][aria-label*='connect']"),
        top_card.locator(f"a[aria-label*='{contact_name}'][aria-label*='connect']"),
        top_card.locator(f"a[aria-label*='{first_name}'][aria-label*='connect']"),
        top_card.locator("button").filter(has_text=re.compile(r"^\s*(\+\s*)?Connect\s*$", re.IGNORECASE)),
        top_card.locator("a").filter(has_text=re.compile(r"^\s*(\+\s*)?Connect\s*$", re.IGNORECASE)),
        top_card.locator("div[role='button']").filter(has_text=re.compile(r"^\s*(\+\s*)?Connect\s*$", re.IGNORECASE))
    ]
    
    for loc in locators:
        try:
            all_matches = loc.all()
            for elem in all_matches:
                if elem.is_visible():
                    aria = elem.get_attribute("aria-label") or ""
                    if aria:
                        if first_name.lower() in aria.lower():
                            connect_btn = elem
                            break
                    else:
                        connect_btn = elem
                        break
            if connect_btn:
                break
        except Exception:
            pass
            
    if not connect_btn:
        print("Connect button not found on profile card. Looking in 'More' dropdown...", file=sys.stderr)
        more_btn = None
        buttons = top_card.locator("button").all()
        for btn in buttons:
            try:
                if btn.is_visible():
                    text = btn.inner_text().lower().strip()
                    if text == "more" or "ellipsis" in (btn.get_attribute("class") or "") or btn.locator(".artdeco-button__text:has-text('More')").count() > 0:
                        more_btn = btn
                        break
            except:
                pass
                
        if more_btn:
            more_btn.click(force=True)
            time.sleep(2)
            connect_option = page.locator(".artdeco-dropdown__content div[role='button']:has-text('Connect'), .artdeco-dropdown__content span:has-text('Connect'), .artdeco-dropdown__content li:has-text('Connect'), .artdeco-dropdown__content a:has-text('Connect')").first
            if connect_option.is_visible():
                connect_btn = connect_option
            else:
                connect_btn = page.locator(".artdeco-dropdown__content [aria-label*='Connect'], .artdeco-dropdown__content [aria-label*='Invite']").first
                
    if not connect_btn or not connect_btn.is_visible():
        print("Failed to find Connect button. Saving debug screenshot.", file=sys.stderr)
        try:
            page.screenshot(path=f"scratch/connect_not_found_{contact_name.replace(' ', '_')}.png", timeout=5000)
        except Exception as e:
            print(f"Failed to capture screenshot: {e}", file=sys.stderr)
        return False
        
    print(f"Clicking Connect button: aria='{connect_btn.get_attribute('aria-label')}' text='{connect_btn.inner_text().strip()}'", file=sys.stderr)
    connect_btn.click(force=True)
    time.sleep(3)
    
    modal_detected = False
    for _ in range(15):
        if page.locator("input[name='email']").first.is_visible():
            print("LinkedIn requires email address. Skipping...", file=sys.stderr)
            dismiss = page.locator("button[aria-label='Dismiss']").first
            if dismiss.is_visible(): dismiss.click(force=True)
            return False
            
        how_know = page.locator("button:has-text('Other'), button:has-text('Connect anyway')").first
        if how_know.is_visible():
            print("Handling 'How do you know' modal...", file=sys.stderr)
            how_know.click(force=True)
            time.sleep(1.5)
            next_btn = page.locator("button:has-text('Next'), button:has-text('Connect')").first
            if next_btn.is_visible():
                next_btn.click(force=True)
                time.sleep(1.5)
            modal_detected = True
            break
            
        add_note = page.locator("button[aria-label='Add a note'], button:has-text('Add a note')").first
        if add_note.is_visible():
            modal_detected = True
            break
            
        send_without = page.locator("button[aria-label='Send without a note'], button:has-text('Send without a note')").first
        if send_without.is_visible():
            modal_detected = True
            break
            
        time.sleep(0.5)
        
    add_note_btn = page.locator("button[aria-label='Add a note'], button:has-text('Add a note')").first
    if add_note_btn.is_visible():
        print("Clicking Add a note button...", file=sys.stderr)
        add_note_btn.click(force=True)
        time.sleep(1.5)
        
        text_area = page.locator("textarea[name='message'], #custom-message").first
        if text_area.is_visible():
            text_area.fill(note_text)
            time.sleep(1)
            
            send_btn = page.locator("button[aria-label='Send now'], button:has-text('Send')").first
            if send_btn.is_visible():
                send_btn.click(force=True)
                print("Connection request note sent successfully!", file=sys.stderr)
                time.sleep(3)
                return True
    else:
        send_without_note = page.locator("button[aria-label='Send without a note'], button:has-text('Send without a note')").first
        if send_without_note.is_visible():
            send_without_note.click(force=True)
            print("Sent connection request without note (note option unavailable).", file=sys.stderr)
            time.sleep(3)
            return True
            
        send_btn = page.locator("button:has-text('Send')").first
        if send_btn.is_visible():
            send_btn.click(force=True)
            print("Sent connection request directly.", file=sys.stderr)
            time.sleep(3)
            return True
            
    print("Could not complete invitation modal. Saving debug screenshot.", file=sys.stderr)
    try:
        page.screenshot(path=f"scratch/connect_modal_failed_{contact_name.replace(' ', '_')}.png", timeout=5000)
    except Exception as e:
        print(f"Failed to capture screenshot: {e}", file=sys.stderr)
    dismiss_btn = page.locator("button[aria-label='Dismiss']").first
    if dismiss_btn.is_visible(): dismiss_btn.click(force=True)
    
    return False

def run_outreach_for_company(company_name, application_id=None):
    db = DatabaseManager()
    ws_url = os.environ.get("AGY_BROWSER_WS_URL")
    if not ws_url:
        print("Error: AGY_BROWSER_WS_URL not found in environment.", file=sys.stderr)
        return
        
    track = "software_ai"
    if application_id:
        app_row = db.query_one("SELECT track_used FROM applications WHERE id = ?", (application_id,))
        if app_row and app_row[0]:
            track = app_row[0]
            
    print(f"Connecting to browser CDP: {ws_url}", file=sys.stderr)
    
    with sync_playwright() as p:
        browser = p.chromium.connect_over_cdp(ws_url)
        context = browser.contexts[0]
        
        page = None
        for p_obj in context.pages:
            url = p_obj.url
            if "127.0.0.1" not in url and "localhost" not in url:
                page = p_obj
                break
                
        if not page:
            print("No non-chat tab found in user's browser context. Opening new tab...", file=sys.stderr)
            context.pages[0].evaluate("window.open('about:blank')")
            time.sleep(3)
            for p_obj in context.pages:
                url = p_obj.url
                if "127.0.0.1" not in url and "localhost" not in url:
                    page = p_obj
                    break
            if not page:
                page = context.pages[0]
                
        initial_url = None
        if page and ("/c/" in page.url or "section=" in page.url):
            initial_url = page.url
            
        try:
            outreach_count = 0
            
            # Step 1: Check for 1st-degree connections at this company first
            first_degree_profiles = find_first_degree_connections(page, company_name, db)
            if first_degree_profiles:
                ranked_1st = rank_profiles_with_gemini(first_degree_profiles, track, company_name)
                print(f"Selected {len(ranked_1st)} top 1st-degree connections for DM outreach.", file=sys.stderr)
                
                for profile in ranked_1st:
                    name = profile["name"]
                    role = profile["role"]
                    profile_url = profile["profile_url"]
                    
                    duplicate = db.query_one(
                        "SELECT id FROM outreach_logs WHERE contact_name = ? OR contact_profile_url = ?",
                        (name, profile_url)
                    )
                    if duplicate:
                        print(f"Skipping duplicate outreach for {name} ({profile_url}).", file=sys.stderr)
                        continue
                        
                    dm_content = generate_first_degree_dm(name, role, company_name)
                    print(f"Drafted 1st-degree DM for {name}:\n\"{dm_content}\"", file=sys.stderr)
                    
                    success = send_dm_to_profile(page, name, profile_url, dm_content)
                    if success:
                        db.execute(
                            "INSERT INTO outreach_logs (application_id, contact_name, contact_role, contact_profile_url, channel, message_content, status) VALUES (?, ?, ?, ?, ?, ?, ?)",
                            (application_id, name, role, profile_url, "linkedin", dm_content, "message_sent")
                        )
                        print(f"Logged 1st degree DM for {name} in database.", file=sys.stderr)
                        outreach_count += 1
                        time.sleep(random.randint(5, 10))
                    
                    if outreach_count >= 2:
                        break
                        
            # Step 2: If we still need outreach (limit to 2 total outreach attempts per company run)
            if outreach_count < 2:
                # Find targeted 2nd/3rd degree hiring managers
                profiles = find_targeted_hiring_managers(page, company_name, track, db)
                if profiles:
                    ranked_targets = rank_profiles_with_gemini(profiles, track, company_name)
                    print(f"Selected {len(ranked_targets)} top 2nd/3rd degree targets for connection outreach.", file=sys.stderr)
                    
                    for profile in ranked_targets:
                        name = profile["name"]
                        role = profile["role"]
                        profile_url = profile["profile_url"]
                        
                        duplicate = db.query_one(
                            "SELECT id FROM outreach_logs WHERE contact_name = ? OR contact_profile_url = ?",
                            (name, profile_url)
                        )
                        if duplicate:
                            print(f"Skipping duplicate connection request for {name} ({profile_url}).", file=sys.stderr)
                            continue
                            
                        note = generate_connection_note(name, role, company_name)
                        print(f"Drafted note for {name} ({len(note)} chars):\n\"{note}\"", file=sys.stderr)
                        
                        success = send_connection_request(page, profile_url, note, name)
                        if success:
                            db.execute(
                                "INSERT INTO outreach_logs (application_id, contact_name, contact_role, contact_profile_url, channel, message_content, status) VALUES (?, ?, ?, ?, ?, ?, ?)",
                                (application_id, name, role, profile_url, "linkedin", note, "invite_sent")
                            )
                            print(f"Logged connection request for {name} in database.", file=sys.stderr)
                            outreach_count += 1
                            time.sleep(random.randint(8, 15))
                        else:
                            # Sleep a bit on failure before retrying next profile to avoid lockups
                            time.sleep(5)
                            
                        if outreach_count >= 2:
                            break
                else:
                    print("No senior hiring managers found on targeted search.", file=sys.stderr)
                    
        finally:
            if 'initial_url' in locals() and initial_url and page and page.url != initial_url:
                try:
                    print(f"Navigating back to chat UI: {initial_url}", file=sys.stderr)
                    page.goto(initial_url, wait_until="domcontentloaded")
                    time.sleep(2)
                except Exception as e:
                    print(f"Failed to navigate back to chat UI: {e}", file=sys.stderr)
            db.close()

if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python linkedin_sender.py <company_name> [application_id]")
        sys.exit(1)
        
    company = sys.argv[1]
    app_id = int(sys.argv[2]) if len(sys.argv) > 2 else None
    run_outreach_for_company(company, app_id)
