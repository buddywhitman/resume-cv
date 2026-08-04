import os
import re
import json
import time
import logging
import urllib.parse
import datetime
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from pathlib import Path
import psycopg2
from dotenv import load_dotenv

# Configure logging
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
log = logging.getLogger("job_scraper.dashboard")

load_dotenv()

SCRAPER_DIR = Path(__file__).parent
TARGETS_FILE = SCRAPER_DIR / "targets.json"
DB_DSN = os.getenv("DATABASE_URL", "postgresql://localhost/job_alerts")
ENABLE_DEV_BYPASS = os.getenv("ENABLE_DEV_BYPASS", "true").lower() in ("true", "1", "yes")

POSTHOG_API_KEY = os.getenv("POSTHOG_API_KEY", "phc_mock_dev_key")
POSTHOG_HOST = os.getenv("POSTHOG_HOST", "https://us.i.posthog.com")

# Load targets track mapping
target_tracks = {}
if TARGETS_FILE.exists():
    try:
        targets = json.loads(TARGETS_FILE.read_text(encoding="utf-8"))
        for t in targets:
            target_tracks[t["id"].lower()] = t.get("track", [])
    except Exception as e:
        log.error(f"Failed to read targets.json: {e}")

def get_job_tracks(target_id: str) -> list[str]:
    return target_tracks.get(target_id.lower(), [])

# Ensure database tables exist
def init_db_schema():
    try:
        conn = psycopg2.connect(DB_DSN)
        with conn.cursor() as cur:
            cur.execute("""
                CREATE TABLE IF NOT EXISTS users (
                    id SERIAL PRIMARY KEY,
                    clerk_id TEXT UNIQUE NOT NULL,
                    email TEXT,
                    name TEXT,
                    is_pro BOOLEAN DEFAULT FALSE,
                    created_at TIMESTAMPTZ DEFAULT NOW()
                );

                CREATE TABLE IF NOT EXISTS user_preferences (
                    user_id INT PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
                    preferred_tracks TEXT[],
                    location_scope TEXT DEFAULT 'all',
                    role_types TEXT[],
                    onboarding_completed BOOLEAN DEFAULT FALSE
                );

                CREATE TABLE IF NOT EXISTS subscriptions (
                    id SERIAL PRIMARY KEY,
                    user_id INT REFERENCES users(id),
                    razorpay_order_id TEXT,
                    razorpay_payment_id TEXT,
                    amount INT,
                    status TEXT,
                    created_at TIMESTAMPTZ DEFAULT NOW()
                );
            """)
            conn.commit()
        conn.close()
        log.info("Database schema initialized successfully.")
    except Exception as e:
        log.warning(f"Could not auto-initialize DB schema: {e}")

init_db_schema()

# Location classification helper
INDIA_LOCATION_RE = re.compile(
    r"\b("
    r"india|bengaluru|bangalore|hyderabad|pune|mumbai|chennai|noida|gurugram|gurgaon|delhi|kolkata"
    r")\b",
    re.IGNORECASE,
)

def classify_location_scope(loc_str: str) -> str:
    if not loc_str:
        return "international"
    if INDIA_LOCATION_RE.search(loc_str):
        return "local"
    return "international"

_STATUS_CACHE = {"timestamp": 0, "data": {}}

def get_scraping_status() -> dict[str, str]:
    now = time.time()
    if now - _STATUS_CACHE["timestamp"] < 5 and _STATUS_CACHE["data"]:
        return _STATUS_CACHE["data"]

    status_dict = {}
    state_path = SCRAPER_DIR / "scraper_state.json"
    today_str = datetime.date.today().strftime("%Y-%m-%d")

    if state_path.exists():
        try:
            state = json.loads(state_path.read_text(encoding="utf-8"))
            if state.get("date") == today_str:
                for tid in state.get("completed", []):
                    status_dict[tid.lower()] = "Completed"
        except Exception as e:
            log.error(f"Error reading scraper_state.json: {e}")

    possible_logs = [
        SCRAPER_DIR / "scraper.log",
        SCRAPER_DIR.parent / "scraper_cron.log"
    ]
    for log_path in possible_logs:
        if not log_path.exists():
            continue
        try:
            file_size = log_path.stat().st_size
            with open(log_path, "r", encoding="utf-8", errors="ignore") as f:
                if file_size > 500 * 1024:
                    f.seek(file_size - 500 * 1024)
                    f.readline()
                for line in f:
                    if today_str not in line:
                        continue
                    if "Scraping [" in line:
                        parts = line.split("Scraping [")
                        if len(parts) > 1:
                            subparts = parts[1].split("]")
                            if len(subparts) > 1:
                                company_name = subparts[1].strip()
                                status_dict.setdefault(company_name.lower(), "Completed")
                    elif "error scraping" in line or "fetch error:" in line:
                        if "error scraping" in line:
                            parts = line.split("error scraping")
                            company_name = parts[1].split(":")[0].strip()
                            status_dict[company_name.lower()] = "Failed"
                        elif "fetch error:" in line:
                            match = re.search(r"\[\w+:([^\]]+)\]", line)
                            if match:
                                slug = match.group(1).lower()
                                status_dict[slug] = "Failed"
        except Exception as e:
            log.error(f"Error parsing log file {log_path}: {e}")

    _STATUS_CACHE["timestamp"] = now
    _STATUS_CACHE["data"] = status_dict
    return status_dict


class DashboardHandler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        pass

    def send_json(self, data, status=200):
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization")
        self.end_headers()
        self.wfile.write(json.dumps(data, ensure_ascii=False).encode("utf-8"))

    def send_html(self, html, status=200):
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(html.encode("utf-8"))

    def do_OPTIONS(self):
        self.send_response(200)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization")
        self.end_headers()

    def parse_body_json(self):
        try:
            content_length = int(self.headers.get("Content-Length", 0))
            if content_length > 0:
                body = self.rfile.read(content_length).decode("utf-8")
                return json.loads(body)
        except Exception as e:
            log.error(f"Error parsing JSON body: {e}")
        return {}

    def do_GET(self):
        parsed_path = urllib.parse.urlparse(self.path)
        path = parsed_path.path
        query = urllib.parse.parse_qs(parsed_path.query)

        # 1. HTML Dashboard Page
        if path == "/":
            html_with_env = HTML_CONTENT.replace("POSTHOG_KEY_PLACEHOLDER", POSTHOG_API_KEY).replace("POSTHOG_HOST_PLACEHOLDER", POSTHOG_HOST)
            self.send_html(html_with_env)
            return

        # 2. API: Get Jobs (with Location Scope + Paywall)
        elif path == "/api/jobs":
            status_filter = query.get("status", ["unreviewed"])[0]
            track_filter = query.get("track", [""])[0]
            search_query = query.get("search", [""])[0].lower()
            role_type_filter = query.get("role_type", ["internship"])[0]
            location_scope = query.get("location_scope", ["all"])[0].lower()
            user_clerk_id = query.get("clerk_id", ["dev_admin"])[0]
            is_pro_param = query.get("is_pro", ["false"])[0].lower() in ("true", "1")

            is_pro_access = ENABLE_DEV_BYPASS or is_pro_param
            try:
                conn = psycopg2.connect(DB_DSN)
                with conn.cursor() as cur:
                    cur.execute("SELECT is_pro FROM users WHERE clerk_id = %s;", (user_clerk_id,))
                    u_row = cur.fetchone()
                    if u_row and u_row[0]:
                        is_pro_access = True

                    conditions = []
                    params = []

                    if status_filter == "unreviewed":
                        conditions.append("reviewed = FALSE AND applied = FALSE")
                    elif status_filter == "reviewed":
                        conditions.append("reviewed = TRUE AND applied = FALSE")
                    elif status_filter == "applied":
                        conditions.append("applied = TRUE")

                    if role_type_filter == "internship":
                        conditions.append("role_type IN ('internship', 'both')")
                    elif role_type_filter == "new_grad":
                        conditions.append("role_type IN ('new_grad', 'both')")
                    elif role_type_filter == "founding_engineer":
                        conditions.append("role_type IN ('founding_engineer', 'both')")

                    if search_query:
                        conditions.append("(LOWER(company) LIKE %s OR LOWER(title) LIKE %s)")
                        params.extend([f"%{search_query}%", f"%{search_query}%"])

                    where_clause = " WHERE " + " AND ".join(conditions) if conditions else ""

                    cur.execute(
                        f"""
                        SELECT id, target_id, company, title, url, location, job_id, posted_at, scraped_at, reviewed, applied, role_type
                        FROM jobs
                        {where_clause}
                        ORDER BY scraped_at DESC
                        """,
                        params
                    )

                    rows = cur.fetchall()
                    jobs = []
                    for row in rows:
                        job_id, target_id, company, title, url, location, ats_job_id, posted_at, scraped_at, reviewed, applied, role_type = row

                        tracks = get_job_tracks(target_id)
                        if track_filter and track_filter.lower() not in [t.lower() for t in tracks]:
                            continue

                        loc_classified = classify_location_scope(location)
                        if location_scope == "local" and loc_classified != "local":
                            continue
                        if location_scope == "international" and loc_classified != "international":
                            continue

                        jobs.append({
                            "id": job_id,
                            "target_id": target_id,
                            "company": company,
                            "title": title,
                            "url": url,
                            "location": location or "unknown",
                            "location_scope": loc_classified,
                            "job_id": ats_job_id or "",
                            "posted_at": posted_at or "",
                            "scraped_at": scraped_at.isoformat(),
                            "reviewed": reviewed,
                            "applied": applied,
                            "role_type": role_type,
                            "tracks": tracks
                        })

                    total_eligible = len(jobs)
                    paywall_triggered = False
                    if not is_pro_access and total_eligible > 20:
                        jobs = jobs[:20]
                        paywall_triggered = True

                    self.send_json({
                        "jobs": jobs,
                        "total_count": total_eligible,
                        "is_pro": is_pro_access,
                        "dev_bypass": ENABLE_DEV_BYPASS,
                        "paywall_triggered": paywall_triggered
                    })
                conn.close()
            except Exception as e:
                log.error(f"Database error in GET /api/jobs: {e}")
                self.send_json({"error": str(e)}, 500)
            return

        # 3. API: Statistics
        elif path == "/api/stats":
            role_type_filter = query.get("role_type", ["internship"])[0]
            try:
                conn = psycopg2.connect(DB_DSN)
                with conn.cursor() as cur:
                    if role_type_filter == "internship":
                        condition = "role_type IN ('internship', 'both')"
                    elif role_type_filter == "new_grad":
                        condition = "role_type IN ('new_grad', 'both')"
                    elif role_type_filter == "founding_engineer":
                        condition = "role_type IN ('founding_engineer', 'both')"
                    else:
                        condition = "1=1"

                    cur.execute(f"SELECT id, location, reviewed, applied FROM jobs WHERE {condition}")
                    rows = cur.fetchall()

                    total = len(rows)
                    pending = sum(1 for r in rows if not r[2] and not r[3])
                    reviewed = sum(1 for r in rows if r[2] and not r[3])
                    applied = sum(1 for r in rows if r[3])

                    local_india = sum(1 for r in rows if classify_location_scope(r[1]) == "local")
                    international = total - local_india

                    stats = {
                        "total": total,
                        "pending": pending,
                        "reviewed": reviewed,
                        "applied": applied,
                        "local_india": local_india,
                        "international": international,
                        "dev_bypass": ENABLE_DEV_BYPASS
                    }
                    self.send_json(stats)
                conn.close()
            except Exception as e:
                log.error(f"Database error in GET /api/stats: {e}")
                self.send_json({"error": str(e)}, 500)
            return

        # 4. API: Get Companies Status
        elif path == "/api/companies":
            status_dict = get_scraping_status()
            companies_list = []
            if TARGETS_FILE.exists():
                try:
                    targets = json.loads(TARGETS_FILE.read_text(encoding="utf-8"))
                    for t in targets:
                        if t.get("scrape_method") == "github_api" or "OSS contribution" in t.get("name", ""):
                            continue
                        name = t.get("name", "")
                        tid = t.get("id", "")
                        status = status_dict.get(name.lower(), status_dict.get(tid.lower(), "Pending"))

                        companies_list.append({
                            "id": tid,
                            "name": name,
                            "ats": t.get("ats", "unknown"),
                            "tracks": t.get("track", []),
                            "status": status
                        })
                    self.send_json({"companies": companies_list})
                except Exception as e:
                    log.error(f"Error reading targets.json in /api/companies: {e}")
                    self.send_json({"error": str(e)}, 500)
            else:
                self.send_json({"error": "targets.json not found"}, 404)
            return

        else:
            self.send_json({"error": "Endpoint not found"}, 404)

    def do_POST(self):
        parsed_path = urllib.parse.urlparse(self.path)
        path = parsed_path.path
        body = self.parse_body_json()

        if path.startswith("/api/job/"):
            parts = path.split("/")
            if len(parts) >= 5:
                job_id = parts[3]
                action = parts[4]

                try:
                    conn = psycopg2.connect(DB_DSN)
                    with conn.cursor() as cur:
                        if action == "review":
                            cur.execute("UPDATE jobs SET reviewed = TRUE WHERE id = %s;", (job_id,))
                        elif action == "unreview":
                            cur.execute("UPDATE jobs SET reviewed = FALSE WHERE id = %s;", (job_id,))
                        elif action == "apply":
                            cur.execute("UPDATE jobs SET applied = TRUE, reviewed = TRUE WHERE id = %s;", (job_id,))
                        elif action == "unapply":
                            cur.execute("UPDATE jobs SET applied = FALSE WHERE id = %s;", (job_id,))

                        conn.commit()
                        self.send_json({"success": True, "job_id": job_id, "action": action})
                    conn.close()
                except Exception as e:
                    log.error(f"Database error updating job {job_id}: {e}")
                    self.send_json({"error": str(e)}, 500)
                return

        elif path == "/api/user/profile":
            clerk_id = body.get("clerk_id", "dev_admin")
            email = body.get("email", "dev@local")
            name = body.get("name", "Developer Admin")
            preferences = body.get("preferences", {})

            try:
                conn = psycopg2.connect(DB_DSN)
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        INSERT INTO users (clerk_id, email, name, is_pro)
                        VALUES (%s, %s, %s, %s)
                        ON CONFLICT (clerk_id) DO UPDATE SET email = EXCLUDED.email, name = EXCLUDED.name
                        RETURNING id, is_pro;
                        """,
                        (clerk_id, email, name, ENABLE_DEV_BYPASS)
                    )
                    user_id, is_pro = cur.fetchone()

                    if preferences:
                        cur.execute(
                            """
                            INSERT INTO user_preferences (user_id, preferred_tracks, location_scope, role_types, onboarding_completed)
                            VALUES (%s, %s, %s, %s, %s)
                            ON CONFLICT (user_id) DO UPDATE SET 
                                preferred_tracks = EXCLUDED.preferred_tracks,
                                location_scope = EXCLUDED.location_scope,
                                role_types = EXCLUDED.role_types,
                                onboarding_completed = EXCLUDED.onboarding_completed;
                            """,
                            (
                                user_id,
                                preferences.get("preferred_tracks", []),
                                preferences.get("location_scope", "all"),
                                preferences.get("role_types", ["internship"]),
                                preferences.get("onboarding_completed", True)
                            )
                        )
                    conn.commit()
                    self.send_json({
                        "success": True, 
                        "user_id": user_id, 
                        "is_pro": is_pro or ENABLE_DEV_BYPASS,
                        "dev_bypass": ENABLE_DEV_BYPASS
                    })
                conn.close()
            except Exception as e:
                log.error(f"Error updating user profile: {e}")
                self.send_json({"error": str(e)}, 500)
            return

        elif path == "/api/payment/create-order":
            order_id = f"order_mock_{int(time.time())}"
            self.send_json({
                "order_id": order_id,
                "amount": 49900,
                "currency": "INR",
                "key_id": os.getenv("RAZORPAY_KEY_ID", "rzp_test_mock_key"),
                "dev_bypass": ENABLE_DEV_BYPASS
            })
            return

        elif path == "/api/payment/verify":
            clerk_id = body.get("clerk_id", "dev_admin")
            order_id = body.get("razorpay_order_id", "order_mock")
            payment_id = body.get("razorpay_payment_id", "pay_mock")

            try:
                conn = psycopg2.connect(DB_DSN)
                with conn.cursor() as cur:
                    cur.execute("UPDATE users SET is_pro = TRUE WHERE clerk_id = %s RETURNING id;", (clerk_id,))
                    row = cur.fetchone()
                    if row:
                        user_id = row[0]
                        cur.execute(
                            """
                            INSERT INTO subscriptions (user_id, razorpay_order_id, razorpay_payment_id, amount, status)
                            VALUES (%s, %s, %s, %s, %s);
                            """,
                            (user_id, order_id, payment_id, 49900, "completed")
                        )
                        conn.commit()
                    self.send_json({"success": True, "is_pro": True, "message": "Pro Access Unlocked Successfully!"})
                conn.close()
            except Exception as e:
                log.error(f"Error verifying payment: {e}")
                self.send_json({"error": str(e)}, 500)
            return

        elif path == "/api/dev/bypass-pro":
            clerk_id = body.get("clerk_id", "dev_admin")
            enable = body.get("enable", True)
            try:
                conn = psycopg2.connect(DB_DSN)
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        INSERT INTO users (clerk_id, email, name, is_pro)
                        VALUES (%s, 'dev@local', 'Developer Admin', %s)
                        ON CONFLICT (clerk_id) DO UPDATE SET is_pro = EXCLUDED.is_pro;
                        """,
                        (clerk_id, enable)
                    )
                    conn.commit()
                conn.close()
                self.send_json({"success": True, "is_pro": enable, "message": f"Dev Bypass set to {enable}"})
            except Exception as e:
                log.error(f"Error in dev bypass: {e}")
                self.send_json({"error": str(e)}, 500)
            return

        else:
            self.send_json({"error": "Endpoint not found"}, 404)


# ---------------------------------------------------------------------------
# FRONTEND HTML & CSS — Mobbin / Dribbble SaaS Aesthetic + PostHog Tracking
# ---------------------------------------------------------------------------

HTML_CONTENT = """<!DOCTYPE html>
<html lang="en" data-theme="dark">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>Career Hub & Job Alerts Dashboard</title>
  <link rel="preconnect" href="https://fonts.googleapis.com">
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
  <link href="https://fonts.googleapis.com/css2?family=Plus+Jakarta+Sans:wght@400;500;600;700;800&family=JetBrains+Mono:wght@400;500&display=swap" rel="stylesheet">
  <script src="https://checkout.razorpay.com/v1/checkout.js"></script>

  <!-- POSTHOG ANALYTICS -->
  <script>
    !function(t,e){var o,n,p,r;e.__SV||(window.posthog=e,e._i=[],e.init=function(i,s,a){function g(t,e){var o=e.split(".");2==o.length&&(t=t[o[0]],e=o[1]),t[e]=function(){t.push([e].concat(Array.prototype.slice.call(arguments,0)))}}
    (p=t.createElement("script")).type="text/javascript",p.async=!0,p.src=s.api_host+"/static/array.js",(r=t.getElementsByTagName("script")[0]).parentNode.insertBefore(p,r);
    var u=e;for(void 0!==a?u=e[a]=[]:a="posthog",u.people=u.people||[],u.toString=function(){return"posthog"},u.clear=function(){u._i=[]},u.ready=function(t){u._i.push(t)},o=0;o<"capture _i identify alias people.set people.set_once set_config register register_once unregister opt_out_capturing has_opted_out_capturing opt_in_capturing reset isFeatureEnabled on".split(" ").length;o++)g(u,o[o]);
    e._i.push([i,s,a])},e.__SV=1)}(document,window.posthog||[]);

    const POSTHOG_KEY = 'POSTHOG_KEY_PLACEHOLDER';
    const POSTHOG_HOST = 'POSTHOG_HOST_PLACEHOLDER';

    if (POSTHOG_KEY !== 'phc_mock_dev_key') {
      posthog.init(POSTHOG_KEY, { api_host: POSTHOG_HOST });
    } else {
      window.posthog = {
        capture: function(event, props) {
          console.log('[PostHog Event Captured]:', event, props);
        }
      };
    }
  </script>

  <style>
    :root {
      --font-main: 'Plus Jakarta Sans', -apple-system, BlinkMacSystemFont, sans-serif;
      --font-code: 'JetBrains Mono', monospace;

      --bg-page: #0b0f19;
      --bg-card: #151c2c;
      --bg-card-hover: #1e273d;
      --bg-nav: rgba(17, 24, 39, 0.85);
      --bg-input: #1b2438;
      
      --text-main: #f8fafc;
      --text-muted: #94a3b8;
      --text-dim: #64748b;
      
      --border-subtle: #1e293b;
      --border-hover: #334155;
      
      --accent: #3b82f6;
      --accent-hover: #60a5fa;
      --accent-light: rgba(59, 130, 246, 0.15);
      
      --badge-india-bg: rgba(16, 185, 129, 0.15);
      --badge-india-text: #34d399;
      --badge-intl-bg: rgba(56, 189, 248, 0.15);
      --badge-intl-text: #38bdf8;
      
      --shadow-sm: 0 1px 2px 0 rgba(0, 0, 0, 0.05);
      --shadow-md: 0 4px 6px -1px rgba(0, 0, 0, 0.3), 0 2px 4px -1px rgba(0, 0, 0, 0.2);
      --shadow-lg: 0 10px 25px -5px rgba(0, 0, 0, 0.4), 0 8px 10px -6px rgba(0, 0, 0, 0.3);
    }

    [data-theme="light"] {
      --bg-page: #f8fafc;
      --bg-card: #ffffff;
      --bg-card-hover: #f1f5f9;
      --bg-nav: rgba(255, 255, 255, 0.9);
      --bg-input: #edf2f7;
      
      --text-main: #0f172a;
      --text-muted: #64748b;
      --text-dim: #94a3b8;
      
      --border-subtle: #e2e8f0;
      --border-hover: #cbd5e1;
      
      --accent: #2563eb;
      --accent-hover: #1d4ed8;
      --accent-light: #eff6ff;
      
      --badge-india-bg: #ecfdf5;
      --badge-india-text: #059669;
      --badge-intl-bg: #f0f9ff;
      --badge-intl-text: #0284c7;
      
      --shadow-sm: 0 1px 2px 0 rgba(0, 0, 0, 0.05);
      --shadow-md: 0 4px 6px -1px rgba(0, 0, 0, 0.08);
      --shadow-lg: 0 10px 25px -5px rgba(0, 0, 0, 0.1);
    }

    * { box-sizing: border-box; margin: 0; padding: 0; }

    body {
      font-family: var(--font-main);
      background-color: var(--bg-page);
      color: var(--text-main);
      min-height: 100vh;
      line-height: 1.5;
      transition: background-color 0.25s ease, color 0.25s ease;
    }

    /* TOP NAVBAR */
    .navbar {
      position: sticky;
      top: 0;
      z-index: 100;
      background: var(--bg-nav);
      backdrop-filter: blur(12px);
      border-bottom: 1px solid var(--border-subtle);
      padding: 0.85rem 2rem;
      display: flex;
      align-items: center;
      justify-content: space-between;
    }

    .brand {
      display: flex;
      align-items: center;
      gap: 0.75rem;
      font-weight: 800;
      font-size: 1.25rem;
      letter-spacing: -0.02em;
    }

    .brand-icon {
      width: 38px;
      height: 38px;
      background: linear-gradient(135deg, #3b82f6, #8b5cf6);
      border-radius: 10px;
      display: flex;
      align-items: center;
      justify-content: center;
      color: white;
      font-size: 1.2rem;
      box-shadow: 0 4px 12px rgba(59, 130, 246, 0.3);
    }

    .nav-actions {
      display: flex;
      align-items: center;
      gap: 1rem;
    }

    .btn {
      display: inline-flex;
      align-items: center;
      gap: 0.5rem;
      padding: 0.5rem 1rem;
      border-radius: 8px;
      font-size: 0.875rem;
      font-weight: 600;
      cursor: pointer;
      border: 1px solid var(--border-subtle);
      background: var(--bg-card);
      color: var(--text-main);
      transition: all 0.2s ease;
    }

    .btn:hover {
      background: var(--bg-card-hover);
      border-color: var(--border-hover);
    }

    .btn-primary {
      background: var(--accent);
      color: white;
      border: none;
    }

    .btn-primary:hover {
      background: var(--accent-hover);
      box-shadow: 0 4px 12px rgba(59, 130, 246, 0.3);
    }

    .dev-badge {
      font-family: var(--font-code);
      font-size: 0.75rem;
      background: rgba(245, 158, 11, 0.15);
      color: #f59e0b;
      border: 1px solid rgba(245, 158, 11, 0.3);
      padding: 0.25rem 0.6rem;
      border-radius: 6px;
      font-weight: 600;
    }

    /* MAIN CONTAINER */
    .container {
      max-width: 1320px;
      margin: 2rem auto;
      padding: 0 1.5rem;
    }

    /* CONTROL PANELS */
    .controls-grid {
      display: grid;
      grid-template-columns: 1fr;
      gap: 1.25rem;
      margin-bottom: 2rem;
    }

    .panel-card {
      background: var(--bg-card);
      border: 1px solid var(--border-subtle);
      border-radius: 14px;
      padding: 1.25rem 1.5rem;
      box-shadow: var(--shadow-sm);
    }

    .filter-group {
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      gap: 1rem;
      justify-content: space-between;
    }

    .segmented-control {
      display: inline-flex;
      background: var(--bg-input);
      padding: 3px;
      border-radius: 10px;
      border: 1px solid var(--border-subtle);
    }

    .segmented-btn {
      padding: 0.45rem 0.9rem;
      font-size: 0.85rem;
      font-weight: 600;
      border-radius: 7px;
      border: none;
      background: transparent;
      color: var(--text-muted);
      cursor: pointer;
      transition: all 0.2s ease;
    }

    .segmented-btn.active {
      background: var(--bg-card);
      color: var(--text-main);
      box-shadow: var(--shadow-sm);
    }

    .search-box {
      position: relative;
      flex-grow: 1;
      max-width: 380px;
    }

    .search-input {
      width: 100%;
      padding: 0.55rem 1rem 0.55rem 2.4rem;
      border-radius: 10px;
      border: 1px solid var(--border-subtle);
      background: var(--bg-input);
      color: var(--text-main);
      font-size: 0.875rem;
      outline: none;
      transition: border-color 0.2s ease;
    }

    .search-input:focus {
      border-color: var(--accent);
    }

    .search-icon {
      position: absolute;
      left: 0.85rem;
      top: 50%;
      transform: translateY(-50%);
      color: var(--text-muted);
      font-size: 0.9rem;
    }

    /* STATS SUMMARY */
    .stats-bar {
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(180px, 1fr));
      gap: 1rem;
      margin-bottom: 2rem;
    }

    .stat-card {
      background: var(--bg-card);
      border: 1px solid var(--border-subtle);
      border-radius: 12px;
      padding: 1.1rem 1.25rem;
      box-shadow: var(--shadow-sm);
    }

    .stat-val {
      font-size: 1.6rem;
      font-weight: 800;
      color: var(--text-main);
      line-height: 1.2;
    }

    .stat-label {
      font-size: 0.8rem;
      color: var(--text-muted);
      font-weight: 600;
      text-transform: uppercase;
      letter-spacing: 0.04em;
      margin-top: 0.25rem;
    }

    /* JOB FEED GRID */
    .jobs-grid {
      display: grid;
      grid-template-columns: repeat(auto-fill, minmax(360px, 1fr));
      gap: 1.25rem;
    }

    .job-card {
      background: var(--bg-card);
      border: 1px solid var(--border-subtle);
      border-radius: 14px;
      padding: 1.35rem;
      display: flex;
      flex-direction: column;
      justify-content: space-between;
      transition: all 0.25s cubic-bezier(0.16, 1, 0.3, 1);
      box-shadow: var(--shadow-sm);
      position: relative;
    }

    .job-card:hover {
      transform: translateY(-3px);
      border-color: var(--border-hover);
      box-shadow: var(--shadow-md);
    }

    .job-header {
      display: flex;
      align-items: flex-start;
      gap: 0.85rem;
      margin-bottom: 0.85rem;
    }

    .company-avatar {
      width: 44px;
      height: 44px;
      border-radius: 10px;
      background: var(--bg-input);
      border: 1px solid var(--border-subtle);
      display: flex;
      align-items: center;
      justify-content: center;
      font-weight: 700;
      font-size: 1.1rem;
      color: var(--accent);
      flex-shrink: 0;
    }

    .job-title {
      font-size: 1rem;
      font-weight: 700;
      color: var(--text-main);
      line-height: 1.3;
      margin-bottom: 0.2rem;
    }

    .company-name {
      font-size: 0.85rem;
      color: var(--text-muted);
      font-weight: 600;
    }

    .job-meta {
      display: flex;
      flex-wrap: wrap;
      gap: 0.5rem;
      margin: 1rem 0;
    }

    .badge {
      font-size: 0.75rem;
      font-weight: 600;
      padding: 0.2rem 0.65rem;
      border-radius: 6px;
      display: inline-flex;
      align-items: center;
      gap: 0.3rem;
    }

    .badge-india {
      background: var(--badge-india-bg);
      color: var(--badge-india-text);
    }

    .badge-intl {
      background: var(--badge-intl-bg);
      color: var(--badge-intl-text);
    }

    .badge-track {
      background: var(--bg-input);
      color: var(--text-muted);
      border: 1px solid var(--border-subtle);
    }

    .job-footer {
      display: flex;
      align-items: center;
      justify-content: space-between;
      border-top: 1px solid var(--border-subtle);
      padding-top: 0.85rem;
      margin-top: 0.5rem;
    }

    .posted-time {
      font-size: 0.75rem;
      color: var(--text-dim);
    }

    .card-actions {
      display: flex;
      align-items: center;
      gap: 0.5rem;
    }

    .btn-sm {
      padding: 0.35rem 0.7rem;
      font-size: 0.8rem;
    }

    /* PAYWALL MODAL */
    .modal-overlay {
      position: fixed;
      top: 0; left: 0; right: 0; bottom: 0;
      background: rgba(0, 0, 0, 0.75);
      backdrop-filter: blur(8px);
      display: flex;
      align-items: center;
      justify-content: center;
      z-index: 1000;
      opacity: 0;
      pointer-events: none;
      transition: opacity 0.25s ease;
    }

    .modal-overlay.active {
      opacity: 1;
      pointer-events: auto;
    }

    .modal-card {
      background: var(--bg-card);
      border: 1px solid var(--border-subtle);
      border-radius: 18px;
      padding: 2.25rem;
      max-width: 480px;
      width: 90%;
      box-shadow: var(--shadow-lg);
      text-align: center;
    }

    .modal-title {
      font-size: 1.4rem;
      font-weight: 800;
      margin-bottom: 0.5rem;
    }

    .modal-subtitle {
      font-size: 0.9rem;
      color: var(--text-muted);
      margin-bottom: 1.5rem;
    }

    .price-tag {
      font-size: 2.2rem;
      font-weight: 800;
      color: var(--accent);
      margin-bottom: 1.5rem;
    }

    .price-tag span {
      font-size: 0.9rem;
      color: var(--text-muted);
      font-weight: 500;
    }
  </style>
</head>

<body>
  <!-- NAVIGATION BAR -->
  <nav class="navbar">
    <div class="brand">
      <div class="brand-icon">⚡</div>
      <div>CareerAlerts <span style="font-size: 0.75rem; color: var(--accent); font-weight: 600;">PRO</span></div>
    </div>
    <div class="nav-actions">
      <span class="dev-badge" id="dev-badge-indicator">⚡ DEV BYPASS ACTIVE</span>
      <button class="btn" id="theme-toggle-btn">☀️ Light</button>
      <button class="btn btn-primary" id="pro-unlock-btn">Unlock Pro</button>
    </div>
  </nav>

  <!-- MAIN CONTENT CONTAINER -->
  <div class="container">
    
    <!-- STATS SUMMARY BAR -->
    <div class="stats-bar">
      <div class="stat-card">
        <div class="stat-val" id="stat-pending">0</div>
        <div class="stat-label">Pending Roles</div>
      </div>
      <div class="stat-card">
        <div class="stat-val" id="stat-india">0</div>
        <div class="stat-label">🇮🇳 India Local</div>
      </div>
      <div class="stat-card">
        <div class="stat-val" id="stat-intl">0</div>
        <div class="stat-label">🌐 International</div>
      </div>
      <div class="stat-card">
        <div class="stat-val" id="stat-applied">0</div>
        <div class="stat-label">Applied</div>
      </div>
    </div>

    <!-- CONTROL PANEL -->
    <div class="controls-grid">
      <div class="panel-card">
        <div class="filter-group">
          
          <!-- LOCATION SCOPE SEGMENT -->
          <div>
            <div style="font-size: 0.75rem; font-weight: 700; color: var(--text-muted); text-transform: uppercase; margin-bottom: 0.3rem;">Location Focus</div>
            <div class="segmented-control">
              <button class="segmented-btn active" data-loc="all">🌍 All Locations</button>
              <button class="segmented-btn" data-loc="local">🇮🇳 India Local</button>
              <button class="segmented-btn" data-loc="international">🌐 International</button>
            </div>
          </div>

          <!-- ROLE TYPE SEGMENT -->
          <div>
            <div style="font-size: 0.75rem; font-weight: 700; color: var(--text-muted); text-transform: uppercase; margin-bottom: 0.3rem;">Role Level</div>
            <div class="segmented-control">
              <button class="segmented-btn active" data-role="internship">🎓 Internship</button>
              <button class="segmented-btn" data-role="new_grad">💼 New Grad</button>
              <button class="segmented-btn" data-role="founding_engineer">🚀 Founding</button>
            </div>
          </div>

          <!-- SEARCH INPUT -->
          <div class="search-box">
            <span class="search-icon">🔍</span>
            <input type="text" id="search-input" class="search-input" placeholder="Search company, title, or skills...">
          </div>

        </div>
      </div>
    </div>

    <!-- JOB CARDS FEED GRID -->
    <div class="jobs-grid" id="jobs-grid-container">
      <!-- Loaded dynamically via JS -->
    </div>

  </div>

  <!-- PAYWALL / UNLOCK MODAL -->
  <div class="modal-overlay" id="paywall-modal">
    <div class="modal-card">
      <div style="font-size: 2.5rem; margin-bottom: 0.5rem;">🔒</div>
      <div class="modal-title">Unlock Unlimited Career Opportunities</div>
      <div class="modal-subtitle">You have reached the 20-role preview limit. Subscribe to unlock 1,120+ company targets with real-time alerts.</div>
      <div class="price-tag">₹499 <span>/ month</span></div>
      <button class="btn btn-primary" style="width: 100%; justify-content: center; padding: 0.75rem;" id="razorpay-pay-btn">Subscribe via Razorpay</button>
      <div style="margin-top: 1rem;">
        <button class="btn" style="width: 100%; justify-content: center;" id="dev-bypass-btn">⚡ Dev Bypass: Unlock Free Pro</button>
      </div>
    </div>
  </div>

  <script>
    let currentLocScope = 'all';
    let currentRoleType = 'internship';
    let currentSearch = '';

    // PostHog Pageview Tracking
    window.posthog.capture('$pageview');

    // Theme Toggle
    const themeBtn = document.getElementById('theme-toggle-btn');
    themeBtn.addEventListener('click', () => {
      const current = document.documentElement.getAttribute('data-theme');
      const next = current === 'dark' ? 'light' : 'dark';
      document.documentElement.setAttribute('data-theme', next);
      themeBtn.innerHTML = next === 'dark' ? '☀️ Light' : '🌙 Dark';
      window.posthog.capture('theme_toggled', { theme: next });
    });

    // Segmented Controls
    document.querySelectorAll('[data-loc]').forEach(btn => {
      btn.addEventListener('click', (e) => {
        document.querySelectorAll('[data-loc]').forEach(b => b.classList.remove('active'));
        btn.classList.add('active');
        currentLocScope = btn.getAttribute('data-loc');
        window.posthog.capture('location_filter_changed', { scope: currentLocScope });
        fetchJobs();
      });
    });

    document.querySelectorAll('[data-role]').forEach(btn => {
      btn.addEventListener('click', (e) => {
        document.querySelectorAll('[data-role]').forEach(b => b.classList.remove('active'));
        btn.classList.add('active');
        currentRoleType = btn.getAttribute('data-role');
        window.posthog.capture('role_level_changed', { role_type: currentRoleType });
        fetchStats();
        fetchJobs();
      });
    });

    // Search Input with Debounce
    let searchTimeout;
    document.getElementById('search-input').addEventListener('input', (e) => {
      currentSearch = e.target.value;
      clearTimeout(searchTimeout);
      searchTimeout = setTimeout(() => {
        if (currentSearch) {
          window.posthog.capture('search_performed', { query: currentSearch });
        }
        fetchJobs();
      }, 350);
    });

    // Fetch Stats
    async function fetchStats() {
      try {
        const res = await fetch(`/api/stats?role_type=${currentRoleType}`);
        const data = await res.json();
        document.getElementById('stat-pending').innerText = data.pending || 0;
        document.getElementById('stat-india').innerText = data.local_india || 0;
        document.getElementById('stat-intl').innerText = data.international || 0;
        document.getElementById('stat-applied').innerText = data.applied || 0;
      } catch (err) {
        console.error("Stats fetch error:", err);
      }
    }

    // Fetch Jobs Feed
    async function fetchJobs() {
      const container = document.getElementById('jobs-grid-container');
      try {
        const url = `/api/jobs?location_scope=${currentLocScope}&role_type=${currentRoleType}&search=${encodeURIComponent(currentSearch)}`;
        const res = await fetch(url);
        const data = await res.json();

        if (data.paywall_triggered) {
          document.getElementById('paywall-modal').classList.add('active');
          window.posthog.capture('paywall_viewed', { total_count: data.total_count });
        } else {
          document.getElementById('paywall-modal').classList.remove('active');
        }

        if (!data.jobs || data.jobs.length === 0) {
          container.innerHTML = '<div style="grid-column: 1/-1; text-align: center; padding: 4rem; color: var(--text-muted);">No roles found matching your criteria.</div>';
          return;
        }

        container.innerHTML = data.jobs.map(j => {
          const isIndia = j.location_scope === 'local';
          const locBadgeClass = isIndia ? 'badge-india' : 'badge-intl';
          const locBadgeText = isIndia ? '🇮🇳 India Local' : '🌐 International';
          const initial = j.company ? j.company.charAt(0).toUpperCase() : 'J';

          return `
            <div class="job-card">
              <div>
                <div class="job-header">
                  <div class="company-avatar">${initial}</div>
                  <div>
                    <div class="job-title">${escapeHtml(j.title)}</div>
                    <div class="company-name">${escapeHtml(j.company)}</div>
                  </div>
                </div>

                <div class="job-meta">
                  <span class="badge ${locBadgeClass}">${locBadgeText} (${escapeHtml(j.location)})</span>
                  ${(j.tracks || []).map(t => `<span class="badge badge-track">${t}</span>`).join('')}
                </div>
              </div>

              <div class="job-footer">
                <span class="posted-time">Scraped ${new Date(j.scraped_at).toLocaleDateString()}</span>
                <div class="card-actions">
                  <button class="btn btn-sm" onclick="markApplied(${j.id}, '${escapeHtml(j.company)}', '${escapeHtml(j.title)}')">Mark Applied</button>
                  <a href="${j.url}" target="_blank" class="btn btn-primary btn-sm" onclick="trackApplyClick('${escapeHtml(j.company)}', '${escapeHtml(j.title)}')">Apply ↗</a>
                </div>
              </div>
            </div>
          `;
        }).join('');

      } catch (err) {
        console.error("Jobs fetch error:", err);
        container.innerHTML = '<div style="grid-column: 1/-1; text-align: center; color: red;">Error loading job feed.</div>';
      }
    }

    async function markApplied(jobId, company, title) {
      try {
        await fetch(`/api/job/${jobId}/apply`, { method: 'POST' });
        window.posthog.capture('job_applied', { job_id: jobId, company: company, title: title });
        fetchStats();
        fetchJobs();
      } catch (e) {
        console.error(e);
      }
    }

    function trackApplyClick(company, title) {
      window.posthog.capture('apply_external_clicked', { company: company, title: title });
    }

    function escapeHtml(str) {
      return (str || '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
    }

    // Dev Bypass Unlock
    document.getElementById('dev-bypass-btn').addEventListener('click', async () => {
      await fetch('/api/dev/bypass-pro', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ enable: true })
      });
      window.posthog.capture('dev_bypass_clicked');
      document.getElementById('paywall-modal').classList.remove('active');
      fetchJobs();
    });

    document.getElementById('pro-unlock-btn').addEventListener('click', () => {
      document.getElementById('paywall-modal').classList.add('active');
      window.posthog.capture('unlock_pro_button_clicked');
    });

    // Initial Load
    fetchStats();
    fetchJobs();
  </script>
</body>
</html>
"""

def run_server(port=8050):
    server_address = ("", port)
    httpd = ThreadingHTTPServer(server_address, DashboardHandler)
    log.info(f"Starting Pro Dashboard on port {port}...")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        log.info("Server stopped by user.")


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="Job alerts dashboard")
    parser.add_argument("--port", type=int, default=8050, help="Port to run server on")
    args = parser.parse_args()
    run_server(args.port)
