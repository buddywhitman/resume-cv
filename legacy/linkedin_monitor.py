import os
import sys
import json
import time
import random
import google.generativeai as genai
from playwright.sync_api import sync_playwright
from db_manager import DatabaseManager

GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY")
if GEMINI_API_KEY:
    genai.configure(api_key=GEMINI_API_KEY)

def generate_followup_message(contact_name, contact_role, company_name):
    """
    Generates a personalized, concise, and high-signal follow-up message using Gemini.
    """
    if not GEMINI_API_KEY:
        # Fallback template
        first_name = contact_name.split()[0]
        return (
            f"Thanks for connecting, {first_name}! I'm Pulkit, an electrical & electronics engineering undergrad at Manipal. "
            f"I've built safety-critical mechatronics stacks and published on receding horizon control in IEEE VTC. "
            f"I'd love to learn if your team at {company_name} is open to early-career/internship roles. Do you have 5 mins to chat sometime?"
        )

    try:
        model = genai.GenerativeModel('gemini-2.0-flash')
        prompt = f"""
Draft a short LinkedIn follow-up message to {contact_name}, who is a {contact_role} at {company_name}, who just accepted my connection request.
The candidate is Pulkit Kumar, a B.Tech EEE pre-final year undergrad at Manipal Institute of Technology (India).
Key high-signal achievements:
- Springer Q1 publication (Scientific Reports), IEEE VTC A* publication.
- 3 EV patents filed (GIS telemetry, mechatronics control).
- Wrote 80k+ lines of safety-critical mechatronics control code in C/C++ on FreeRTOS.
- Built hybrid recommender engines & voice AI workflows.

The message must be professional, high signal, hyper-personalized, and STRICTLY under 400 characters (around 2-3 sentences).
Ask concisely for a referral or a direct role in early-career / internship openings.
Do NOT include quotes, placeholders, or explanations. Keep it natural, direct, and impactful.
"""
        response = model.generate_content(prompt)
        msg = response.text.strip().replace('"', '')
        if len(msg) > 390:
            msg = msg[:387] + "..."
        return msg
    except Exception as e:
        print(f"Error generating follow-up DM via Gemini: {e}", file=sys.stderr)
        first_name = contact_name.split()[0]
        return (
            f"Thanks for connecting, {first_name}! I'm Pulkit, an electrical & electronics engineering undergrad at Manipal. "
            f"I've built safety-critical mechatronics stacks and published on receding horizon control in IEEE VTC. "
            f"I'd love to learn if your team at {company_name} is open to early-career/internship roles. Do you have 5 mins to chat sometime?"
        )

def get_recent_connections(page):
    """
    Parses the connections page to extract names of recently added connections.
    """
    print("Parsing connections list...", file=sys.stderr)
    connections = []
    
    # Let's locate all connection cards
    items = page.locator(".mn-connection-card").all()
    if not items:
        # Fallback to general list items or headers if selectors differ
        items = page.locator("li").all()
        
    for item in items:
        try:
            name_elem = item.locator(".mn-connection-card__name").first
            if not name_elem.is_visible():
                continue
            name = name_elem.inner_text().strip()
            
            profile_link = item.locator("a[href*='/in/']").first
            profile_url = profile_link.get_attribute("href") if profile_link.is_visible() else None
            if profile_url:
                profile_url = profile_url.split("?")[0]
            
            message_btn = item.locator("a:has-text('Message'), button:has-text('Message')").first
            
            connections.append({
                "name": name,
                "profile_url": profile_url,
                "message_button": message_btn
            })
        except Exception as e:
            pass
            
    # Fallback to heuristic search if standard selectors didn't match anything
    if not connections:
        print("Standard card selectors empty, trying heuristic text extraction...", file=sys.stderr)
        links = page.locator("a[href*='/in/']").all()
        seen_profiles = set()
        for link in links:
            try:
                text = link.inner_text().strip()
                url = link.get_attribute("href")
                if url:
                    url = url.split("?")[0]
                if text and url and url not in seen_profiles:
                    lines = text.split("\n")
                    name = lines[0].strip()
                    if name and len(name) < 50 and not any(k in name.lower() for k in ["profile picture", "view profile"]):
                        seen_profiles.add(url)
                        connections.append({
                            "name": name,
                            "profile_url": url
                        })
            except:
                pass
                
    print(f"Extracted {len(connections)} connections from the page.", file=sys.stderr)
    return connections

def send_message_to_connection(page, name, message_content):
    """
    Opens the messaging dialog and sends a message to the specified connection.
    """
    print(f"Opening chat with {name}...", file=sys.stderr)
    
    # Try finding the message button on the current connections page
    msg_btn = page.locator(f"a[aria-label^='Send a message to {name}'], a[aria-label^='Message {name}'], a:has-text('Send a message to {name}')").first
    if not msg_btn.is_visible():
        msg_btn = page.get_by_text(f"Send a message to {name}").first
        if not msg_btn.is_visible():
            msg_btn = page.locator("a").filter(has_text="Message").first
            
    if msg_btn.is_visible():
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
                print(f"Successfully sent message to {name}.", file=sys.stderr)
                time.sleep(2)
                return True
    
    print(f"Failed to send message directly on page. Attempting profile navigation for {name}...", file=sys.stderr)
    return False

def monitor_and_outreach():
    db = DatabaseManager()
    ws_url = os.environ.get("AGY_BROWSER_WS_URL")
    if not ws_url:
        print("Error: AGY_BROWSER_WS_URL not found in environment.", file=sys.stderr)
        return
        
    print(f"Connecting to browser CDP: {ws_url}", file=sys.stderr)
    with sync_playwright() as p:
        browser = p.chromium.connect_over_cdp(ws_url)
        context = browser.contexts[0]
        
        # Look for an existing page that isn't the chat UI
        page = None
        for p_obj in context.pages:
            url = p_obj.url
            if "127.0.0.1" not in url and "localhost" not in url:
                page = p_obj
                break
                
        if not page:
            print("No non-chat tab found in browser. Opening new tab via window.open...", file=sys.stderr)
            # Run window.open via page 0
            context.pages[0].evaluate("window.open('about:blank')")
            time.sleep(3)
            # Recheck pages
            for p_obj in context.pages:
                url = p_obj.url
                if "127.0.0.1" not in url and "localhost" not in url:
                    page = p_obj
                    break
            
            if not page:
                print("Fallback: Using the first page (might navigate chat away).", file=sys.stderr)
                page = context.pages[0]
                
        initial_url = None
        if page and ("/c/" in page.url or "section=" in page.url):
            initial_url = page.url
            print(f"Stored initial chat URL for restore: {initial_url}", file=sys.stderr)
            
        try:
            # Navigate to connections page
            print("Navigating to LinkedIn connections page...", file=sys.stderr)
            page.goto("https://www.linkedin.com/mynetwork/invite-connect/connections/", wait_until="domcontentloaded")
            time.sleep(4)
            
            connections = get_recent_connections(page)
            
            # Fetch pending connection invitations from database
            pending_outreach = db.query_all(
                "SELECT id, contact_name, contact_role, contact_profile_url, (SELECT name FROM company_intelligence WHERE company_intelligence.id = (SELECT company_id FROM applications WHERE applications.id = outreach_logs.application_id)) AS company_name FROM outreach_logs WHERE status = 'invite_sent'"
            )
            print(f"Found {len(pending_outreach)} pending connection invitations in database.", file=sys.stderr)
            
            # Map by profile URL (preferred) or lowercase name
            pending_by_url = {}
            pending_by_name = {}
            for row in pending_outreach:
                db_id, contact_name, contact_role, contact_profile_url, company_name = row
                company_name = company_name or "your organization"
                if contact_profile_url:
                    pending_by_url[contact_profile_url.lower().strip()] = (db_id, contact_name, contact_role, company_name)
                pending_by_name[contact_name.lower().strip()] = (db_id, contact_name, contact_role, company_name)
            
            for conn in connections:
                conn_name_lower = conn["name"].lower().strip()
                conn_url = conn["profile_url"]
                conn_url_lower = conn_url.lower().strip() if conn_url else None
                
                # Match
                match_info = None
                if conn_url_lower and conn_url_lower in pending_by_url:
                    match_info = pending_by_url[conn_url_lower]
                else:
                    # Match name
                    for pending_name, info in pending_by_name.items():
                        if pending_name in conn_name_lower or conn_name_lower in pending_name:
                            match_info = info
                            break
                            
                if match_info:
                    db_id, contact_name, contact_role, company_name = match_info
                    print(f"MATCH FOUND: {conn['name']} has accepted the connection request!", file=sys.stderr)
                    
                    # Update status in DB first to connected (prevents duplicate runs)
                    db.execute(
                        "UPDATE outreach_logs SET status = 'connected', last_checked_at = CURRENT_TIMESTAMP WHERE id = ?",
                        (db_id,)
                    )
                    
                    # Generate/Draft follow-up message using Gemini
                    follow_up = generate_followup_message(contact_name, contact_role, company_name)
                    print(f"Follow-up message drafted:\n\"{follow_up}\"", file=sys.stderr)
                    
                    # Send message
                    sent = send_message_to_connection(page, conn["name"], follow_up)
                    if sent:
                        db.execute(
                            "UPDATE outreach_logs SET status = 'message_sent' WHERE id = ?",
                            (db_id,)
                        )
                        print(f"Logged message sent to {conn['name']}.", file=sys.stderr)
                    else:
                        print(f"Could not send message to {conn['name']} on this pass.", file=sys.stderr)
                        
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
    monitor_and_outreach()
