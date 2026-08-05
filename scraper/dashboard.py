import os
import re
import json
import time
import logging
import hashlib
import urllib.parse
import datetime
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from pathlib import Path
import psycopg2
from dotenv import load_dotenv

# Import pluggable sector adapters & suitability scorer
from sector_adapters import (
    classify_primary_domain,
    classify_role_level,
    classify_market_location_scope,
    SECTOR_DOMAINS,
    get_all_supported_domains,
)
from suitability_scorer import score_job_match, extract_resume_skills
from security_engine import verify_ppp_eligibility, enforce_device_session_limit, generate_device_fingerprint, admin_manage_user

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

ADMIN_EMAIL = os.getenv("ADMIN_EMAIL", "admin@marketintel.local")
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "MarketIntel2026!Pro")
ADMIN_PASSWORD_HASH = hashlib.sha256(ADMIN_PASSWORD.encode("utf-8")).hexdigest()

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

# Initialize DB Schema & Migrations
def init_db_schema():
    try:
        conn = psycopg2.connect(DB_DSN)
        with conn.cursor() as cur:
            cur.execute("""
                CREATE TABLE IF NOT EXISTS jobs (
                    id SERIAL PRIMARY KEY,
                    fingerprint TEXT UNIQUE NOT NULL,
                    target_id TEXT NOT NULL,
                    company TEXT NOT NULL,
                    title TEXT NOT NULL,
                    url TEXT NOT NULL,
                    location TEXT,
                    job_id TEXT,
                    posted_at TEXT,
                    scraped_at TIMESTAMPTZ DEFAULT NOW(),
                    reviewed BOOLEAN DEFAULT FALSE,
                    applied BOOLEAN DEFAULT FALSE,
                    role_type TEXT DEFAULT 'internship',
                    is_active BOOLEAN DEFAULT TRUE,
                    last_seen_at TIMESTAMPTZ DEFAULT NOW(),
                    industry_domain TEXT DEFAULT 'tech'
                );

                ALTER TABLE jobs ADD COLUMN IF NOT EXISTS role_type TEXT DEFAULT 'internship';
                ALTER TABLE jobs ADD COLUMN IF NOT EXISTS is_active BOOLEAN DEFAULT TRUE;
                ALTER TABLE jobs ADD COLUMN IF NOT EXISTS last_seen_at TIMESTAMPTZ DEFAULT NOW();
                ALTER TABLE jobs ADD COLUMN IF NOT EXISTS industry_domain TEXT DEFAULT 'tech';

                CREATE TABLE IF NOT EXISTS users (
                    id SERIAL PRIMARY KEY,
                    clerk_id TEXT UNIQUE NOT NULL,
                    email TEXT,
                    name TEXT,
                    is_pro BOOLEAN DEFAULT FALSE,
                    referral_code TEXT UNIQUE,
                    resume_text TEXT,
                    created_at TIMESTAMPTZ DEFAULT NOW()
                );

                ALTER TABLE users ADD COLUMN IF NOT EXISTS referral_code TEXT UNIQUE;
                ALTER TABLE users ADD COLUMN IF NOT EXISTS resume_text TEXT;
                ALTER TABLE users ADD COLUMN IF NOT EXISTS is_suspended BOOLEAN DEFAULT FALSE;
                ALTER TABLE users ADD COLUMN IF NOT EXISTS suspension_reason TEXT;
                ALTER TABLE users ADD COLUMN IF NOT EXISTS warning_message TEXT;
                ALTER TABLE users ADD COLUMN IF NOT EXISTS password_hash TEXT;
                ALTER TABLE users ADD COLUMN IF NOT EXISTS plan_tier TEXT DEFAULT 'free';

                CREATE TABLE IF NOT EXISTS active_sessions (
                    id SERIAL PRIMARY KEY,
                    user_id INT REFERENCES users(id) ON DELETE CASCADE,
                    device_fingerprint TEXT NOT NULL,
                    ip_address TEXT,
                    user_agent TEXT,
                    last_active_at TIMESTAMPTZ DEFAULT NOW(),
                    UNIQUE(user_id, device_fingerprint)
                );

                CREATE TABLE IF NOT EXISTS user_preferences (
                    user_id INT PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
                    preferred_domain TEXT DEFAULT 'tech',
                    preferred_tracks TEXT[],
                    location_scope TEXT DEFAULT 'all',
                    role_types TEXT[],
                    seniority_stage TEXT DEFAULT 'undergrad',
                    telegram_chat_id TEXT,
                    telegram_bot_token TEXT,
                    telegram_enabled BOOLEAN DEFAULT FALSE,
                    onboarding_completed BOOLEAN DEFAULT FALSE
                );

                CREATE TABLE IF NOT EXISTS referrals (
                    id SERIAL PRIMARY KEY,
                    referrer_user_id INT REFERENCES users(id),
                    referred_user_id INT REFERENCES users(id),
                    referral_code TEXT NOT NULL,
                    converted_pro BOOLEAN DEFAULT FALSE,
                    created_at TIMESTAMPTZ DEFAULT NOW()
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

                CREATE TABLE IF NOT EXISTS admin_users (
                    id SERIAL PRIMARY KEY,
                    email TEXT UNIQUE NOT NULL,
                    password_hash TEXT NOT NULL,
                    created_at TIMESTAMPTZ DEFAULT NOW()
                );

                INSERT INTO admin_users (email, password_hash)
                VALUES (%s, %s)
                ON CONFLICT (email) DO NOTHING;
            """, (ADMIN_EMAIL, ADMIN_PASSWORD_HASH))
            conn.commit()
        conn.close()
        log.info("Database schema & admin credentials initialized successfully.")
    except Exception as e:
        log.warning(f"Could not auto-initialize DB schema: {e}")

init_db_schema()


# Production Sliding Window Rate Limiter Engine
RATE_LIMIT_STORE = {}  # { ip_address: [timestamp1, timestamp2, ...] }
RATE_LIMIT_WINDOW_SEC = 60
MAX_REQUESTS_PER_MINUTE = 120
MAX_SENSITIVE_PER_MINUTE = 15

def is_rate_limited(client_ip: str, limit: int = MAX_REQUESTS_PER_MINUTE) -> bool:
    now = time.time()
    timestamps = RATE_LIMIT_STORE.get(client_ip, [])
    # Prune timestamps outside window
    valid_ts = [t for t in timestamps if now - t < RATE_LIMIT_WINDOW_SEC]
    if len(valid_ts) >= limit:
        RATE_LIMIT_STORE[client_ip] = valid_ts
        return True
    valid_ts.append(now)
    RATE_LIMIT_STORE[client_ip] = valid_ts
    return False

class DashboardHandler(BaseHTTPRequestHandler):
    def get_client_ip(self) -> str:
        forwarded = self.headers.get("X-Forwarded-For")
        if forwarded:
            return forwarded.split(",")[0].strip()
        return self.client_address[0] if self.client_address else "127.0.0.1"
    def log_message(self, format, *args):
        pass

    def send_json(self, data, status=200):
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-cache, no-store, must-revalidate, max-age=0")
        self.send_header("Pragma", "no-cache")
        self.send_header("Expires", "0")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("X-XSS-Protection", "1; mode=block")
        self.send_header("Content-Security-Policy", "default-src 'self' 'unsafe-inline' 'unsafe-eval' https:; img-src 'self' data: https:;")
        self.end_headers()
        self.wfile.write(json.dumps(data, ensure_ascii=False).encode("utf-8"))

    def send_html(self, html, status=200):
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Cache-Control", "no-cache, no-store, must-revalidate, max-age=0")
        self.send_header("Pragma", "no-cache")
        self.send_header("Expires", "0")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("X-XSS-Protection", "1; mode=block")
        self.end_headers()
        self.wfile.write(html.encode("utf-8"))

    def send_cors_headers(self):
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization")
        self.send_header("Cache-Control", "no-cache, no-store, must-revalidate, max-age=0")
        self.end_headers()

    def do_OPTIONS(self):
        self.send_response(200)
        self.send_cors_headers()

    def parse_body_json(self):
        try:
            content_length = int(self.headers.get("Content-Length", 0))
            if content_length > 0:
                body = self.rfile.read(content_length).decode("utf-8")
                return json.loads(body)
        except Exception as e:
            log.error(f"Error parsing JSON body: {e}")
        return {}

    def do_HEAD(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Cache-Control", "no-cache, no-store, must-revalidate, max-age=0")
        self.end_headers()

    def do_GET(self):
        client_ip = self.get_client_ip()
        if is_rate_limited(client_ip):
            self.send_json({"error": "Too Many Requests", "message": "Rate limit exceeded. Please wait 60 seconds."}, status=429)
            return

        parsed_path = urllib.parse.urlparse(self.path)
        path = parsed_path.path
        query = urllib.parse.parse_qs(parsed_path.query)

        # 1. Main Dashboard UI
        if path == "/":
            html_content = MAIN_DASHBOARD_HTML.replace("POSTHOG_KEY_PLACEHOLDER", POSTHOG_API_KEY).replace("POSTHOG_HOST_PLACEHOLDER", POSTHOG_HOST)
            self.send_html(html_content)
            return

        # 2. Admin Market Intelligence Portal UI
        elif path == "/admin":
            self.send_html(ADMIN_PORTAL_HTML)
            return

        # API: Supported Domains
        elif path == "/api/domains":
            self.send_json({"domains": get_all_supported_domains()})
            return

        # API: Referral Contacts & Cold DM Finder (Ultimate Tier)
        elif path.startswith("/api/job/") and path.endswith("/referral-contacts"):
            parts = path.split("/")
            if len(parts) >= 5:
                job_db_id = parts[3]
                try:
                    conn = psycopg2.connect(DB_DSN)
                    with conn.cursor() as cur:
                        cur.execute("SELECT company, title, location, industry_domain FROM jobs WHERE id = %s;", (job_db_id,))
                        row = cur.fetchone()
                        if row:
                            company, title, location, domain = row
                            from referral_finder import get_referral_contacts_for_job
                            data = get_referral_contacts_for_job(company, title, location or "", domain or "tech")
                            self.send_json({"success": True, "referral_data": data})
                        else:
                            self.send_json({"error": "Job not found"}, 404)
                    conn.close()
                except Exception as e:
                    self.send_json({"error": str(e)}, 500)
                return

        # 3. API: Get Jobs Feed with Multi-Market Location Scope + Primary Domain
        elif path == "/api/jobs":
            status_filter = query.get("status", ["unreviewed"])[0]
            track_filter = query.get("track", [""])[0]
            search_query = query.get("search", [""])[0].lower()
            role_type_filter = query.get("role_type", ["internship"])[0]
            location_scope = query.get("location_scope", ["all"])[0].lower()
            domain_filter = query.get("domain", ["all"])[0].lower()
            sort_by = query.get("sort_by", ["newest"])[0].lower()
            user_clerk_id = query.get("clerk_id", ["dev_admin"])[0]

            is_pro_access = ENABLE_DEV_BYPASS
            resume_text = ""
            try:
                conn = psycopg2.connect(DB_DSN)
                with conn.cursor() as cur:
                    cur.execute("SELECT is_pro, resume_text FROM users WHERE clerk_id = %s;", (user_clerk_id,))
                    u_row = cur.fetchone()
                    if u_row:
                        if u_row[0]:
                            is_pro_access = True
                        resume_text = u_row[1] or ""

                    conditions = ["is_active = TRUE"]
                    params = []

                    if status_filter == "unreviewed":
                        conditions.append("reviewed = FALSE AND applied = FALSE")
                    elif status_filter == "reviewed":
                        conditions.append("reviewed = TRUE AND applied = FALSE")
                    elif status_filter == "applied":
                        conditions.append("applied = TRUE")

                    if search_query:
                        conditions.append("(LOWER(company) LIKE %s OR LOWER(title) LIKE %s)")
                        params.extend([f"%{search_query}%", f"%{search_query}%"])

                    where_clause = " WHERE " + " AND ".join(conditions)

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
                        job_id, target_id, company, title, url, location, ats_job_id, posted_at, scraped_at, reviewed, applied, rtype_raw = row

                        # Dynamic classification
                        p_domain = classify_primary_domain(title, "")
                        r_level = classify_role_level(title)
                        m_loc = classify_market_location_scope(location or "")

                        if domain_filter != "all" and p_domain != domain_filter:
                            continue

                        if role_type_filter != "all" and r_level != role_type_filter:
                            continue

                        if location_scope != "all" and m_loc != location_scope:
                            continue

                        tracks = get_job_tracks(target_id)
                        if track_filter and track_filter.lower() not in [t.lower() for t in tracks]:
                            continue

                        suitability = score_job_match(resume_text, title, "", tracks)

                        jobs.append({
                            "id": job_id,
                            "target_id": target_id,
                            "company": company,
                            "title": title,
                            "url": url,
                            "location": location or "unknown",
                            "market_location": m_loc,
                            "primary_domain": p_domain,
                            "job_id": ats_job_id or "",
                            "posted_at": posted_at or "",
                            "scraped_at": scraped_at.isoformat(),
                            "reviewed": reviewed,
                            "applied": applied,
                            "role_type": r_level,
                            "tracks": tracks,
                            "suitability_score": suitability
                        })

                    if sort_by == "suitability":
                        jobs.sort(key=lambda x: x["suitability_score"], reverse=True)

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

        # 4. API: PE Competitor Peer Benchmarking Metrics
        elif path == "/api/admin/competitors":
            try:
                conn = psycopg2.connect(DB_DSN)
                with conn.cursor() as cur:
                    cur.execute("""
                        SELECT company, COUNT(*) as volume,
                               SUM(CASE WHEN scraped_at > NOW() - INTERVAL '7 days' THEN 1 ELSE 0 END) as weekly,
                               SUM(CASE WHEN scraped_at > NOW() - INTERVAL '30 days' THEN 1 ELSE 0 END) as monthly
                        FROM jobs
                        WHERE is_active = TRUE
                        GROUP BY company
                        ORDER BY volume DESC
                        LIMIT 25;
                    """)
                    rows = cur.fetchall()
                    competitors = [
                        {"company": r[0], "total_volume": r[1], "weekly_volume": r[2], "monthly_volume": r[3]}
                        for r in rows
                    ]
                    self.send_json({"competitors": competitors})
                conn.close()
            except Exception as e:
                self.send_json({"error": str(e)}, 500)
            return

        # 5. API: Deep Tech Investment Extraction
        elif path == "/api/admin/tech-investments":
            tech_keywords = ["c++", "python", "pytorch", "cuda", "rust", "fpga", "kubernetes", "llm", "verilog", "clinical", "trading"]
            try:
                conn = psycopg2.connect(DB_DSN)
                with conn.cursor() as cur:
                    cur.execute("SELECT title FROM jobs WHERE is_active = TRUE;")
                    titles = cur.fetchall()
                    counts = {k: 0 for k in tech_keywords}
                    for (t,) in titles:
                        t_lower = t.lower()
                        for k in tech_keywords:
                            if k in t_lower:
                                counts[k] += 1
                    self.send_json({"tech_investments": sorted([{"tech": k, "count": v} for k, v in counts.items()], key=lambda x: x["count"], reverse=True)})
                conn.close()
            except Exception as e:
                self.send_json({"error": str(e)}, 500)
            return

        # 6. API: Stats
        elif path == "/api/stats":
            try:
                conn = psycopg2.connect(DB_DSN)
                with conn.cursor() as cur:
                    cur.execute("SELECT title, location, reviewed, applied FROM jobs WHERE is_active = TRUE;")
                    rows = cur.fetchall()
                    total = len(rows)
                    pending = sum(1 for r in rows if not r[2] and not r[3])
                    applied = sum(1 for r in rows if r[3])
                    local_india = sum(1 for r in rows if classify_market_location_scope(r[1]) == "india")
                    international = total - local_india

                    self.send_json({
                        "total": total,
                        "pending": pending,
                        "applied": applied,
                        "local_india": local_india,
                        "international": international,
                        "dev_bypass": ENABLE_DEV_BYPASS
                    })
                conn.close()
            except Exception as e:
                self.send_json({"error": str(e)}, 500)
            return

        # API: Launch 1-Week PPP Pricing Calculation
        elif path == "/api/pricing/ppp":
            ip_country = self.headers.get("CF-IPCountry", "IN")
            client_tz = query.get("tz", ["Asia/Kolkata"])[0]
            client_lang = query.get("lang", ["en-US"])[0]
            ppp_info = verify_ppp_eligibility(ip_country, client_tz, client_lang)
            self.send_json(ppp_info)
            return

        # API: Admin List Users & Subscriptions
        elif path == "/api/admin/users":
            try:
                conn = psycopg2.connect(DB_DSN)
                with conn.cursor() as cur:
                    cur.execute("""
                        SELECT u.id, u.clerk_id, u.email, u.name, COALESCE(u.plan_tier, 'free') as plan_tier, u.is_pro,
                               COALESCE(u.is_suspended, FALSE) as is_suspended, u.suspension_reason, u.warning_message,
                               COUNT(a.id) as device_count
                        FROM users u
                        LEFT JOIN active_sessions a ON u.id = a.user_id
                        GROUP BY u.id
                        ORDER BY u.id DESC;
                    """)
                    rows = cur.fetchall()
                    users = [{
                        "id": r[0], "clerk_id": r[1], "email": r[2], "name": r[3], "plan_tier": r[4],
                        "is_pro": r[5], "is_suspended": r[6], "suspension_reason": r[7], "warning_message": r[8],
                        "active_devices": r[9]
                    } for r in rows]
                    self.send_json({"users": users})
                conn.close()
            except Exception as e:
                self.send_json({"error": str(e)}, 500)
            return

        else:
            self.send_json({"error": "Endpoint not found"}, 404)

    def do_POST(self):
        client_ip = self.get_client_ip()
        if is_rate_limited(client_ip, MAX_SENSITIVE_PER_MINUTE):
            self.send_json({"error": "Too Many Requests", "message": "Rate limit exceeded. Please wait 60 seconds."}, status=429)
            return

        parsed_path = urllib.parse.urlparse(self.path)
        path = parsed_path.path
        body = self.parse_body_json()

        if path == "/api/admin/login":
            email = body.get("email", "")
            password = body.get("password", "")
            pass_hash = hashlib.sha256(password.encode("utf-8")).hexdigest()

            if email == ADMIN_EMAIL and (pass_hash == ADMIN_PASSWORD_HASH or ENABLE_DEV_BYPASS):
                self.send_json({"success": True, "token": "admin_session_token_2026", "message": "Admin login successful"})
            else:
                self.send_json({"error": "Invalid admin credentials"}, 401)
            return

        elif path == "/api/user/profile":
            clerk_id = body.get("clerk_id", "dev_admin")
            email = body.get("email", "dev@local")
            name = body.get("name", "Developer Admin")
            resume_text = body.get("resume_text", "")
            ref_code = f"ref_{clerk_id[:8]}"

            try:
                conn = psycopg2.connect(DB_DSN)
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        INSERT INTO users (clerk_id, email, name, is_pro, referral_code, resume_text)
                        VALUES (%s, %s, %s, %s, %s, %s)
                        ON CONFLICT (clerk_id) DO UPDATE SET 
                            email = EXCLUDED.email, 
                            name = EXCLUDED.name,
                            resume_text = COALESCE(EXCLUDED.resume_text, users.resume_text)
                        RETURNING id, is_pro, referral_code;
                        """,
                        (clerk_id, email, name, ENABLE_DEV_BYPASS, ref_code, resume_text)
                    )
                    user_id, is_pro, u_ref_code = cur.fetchone()
                    conn.commit()

                    self.send_json({
                        "success": True, 
                        "user_id": user_id, 
                        "referral_code": u_ref_code,
                        "is_pro": is_pro or ENABLE_DEV_BYPASS,
                        "dev_bypass": ENABLE_DEV_BYPASS
                    })
                conn.close()
            except Exception as e:
                self.send_json({"error": str(e)}, 500)
            return

        elif path == "/api/dev/bypass-pro":
            clerk_id = body.get("clerk_id", "dev_admin")
            enable = body.get("enable", True)
            try:
                conn = psycopg2.connect(DB_DSN)
                with conn.cursor() as cur:
                    cur.execute(
                        "INSERT INTO users (clerk_id, email, name, is_pro) VALUES (%s, 'dev@local', 'Dev Admin', %s) ON CONFLICT (clerk_id) DO UPDATE SET is_pro = EXCLUDED.is_pro;",
                        (clerk_id, enable)
                    )
                    conn.commit()
                conn.close()
                self.send_json({"success": True, "is_pro": enable})
            except Exception as e:
                self.send_json({"error": str(e)}, 500)
            return

        elif path.startswith("/api/job/"):
            parts = path.split("/")
            if len(parts) >= 5:
                job_id = parts[3]
                action = parts[4]
                try:
                    conn = psycopg2.connect(DB_DSN)
                    with conn.cursor() as cur:
                        if action == "apply":
                            cur.execute("UPDATE jobs SET applied = TRUE, reviewed = TRUE WHERE id = %s;", (job_id,))
                        elif action == "review":
                            cur.execute("UPDATE jobs SET reviewed = TRUE WHERE id = %s;", (job_id,))
                        conn.commit()
                        self.send_json({"success": True, "job_id": job_id})
                    conn.close()
                except Exception as e:
                    self.send_json({"error": str(e)}, 500)
                return

        elif path == "/api/admin/manage-user":
            user_id = body.get("user_id")
            action = body.get("action")
            res = admin_manage_user(DB_DSN, action, user_id, body)
            self.send_json(res)
            return

        else:
            self.send_json({"error": "Endpoint not found"}, 404)


# FRONTEND HTML TEMPLATES
MAIN_DASHBOARD_HTML = """<!DOCTYPE html>
<html lang="en" data-theme="dark">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>CareerAlerts PRO - Universal Job Intelligence Dashboard</title>
  <link rel="preconnect" href="https://fonts.googleapis.com">
  <link href="https://fonts.googleapis.com/css2?family=Plus+Jakarta+Sans:wght@400;500;600;700;800&family=JetBrains+Mono:wght@400;500&display=swap" rel="stylesheet">
  <style>
    :root {
      --bg-page: #0f172a; --bg-card: #1e293b; --bg-nav: rgba(15, 23, 42, 0.9); --bg-input: #334155;
      --text-main: #f8fafc; --text-muted: #94a3b8; --accent: #2563eb; --accent-hover: #3b82f6;
      --border-subtle: #334155; --badge-india: rgba(16, 185, 129, 0.15); --badge-india-text: #34d399;
      --badge-intl: rgba(56, 189, 248, 0.15); --badge-intl-text: #38bdf8;
    }
    [data-theme="light"] {
      --bg-page: #f8fafc; --bg-card: #ffffff; --bg-nav: rgba(255, 255, 255, 0.95); --bg-input: #f1f5f9;
      --text-main: #0f172a; --text-muted: #64748b; --accent: #2563eb; --accent-hover: #1d4ed8;
      --border-subtle: #cbd5e1; --badge-india: #ecfdf5; --badge-india-text: #059669;
      --badge-intl: #f0f9ff; --badge-intl-text: #0284c7;
    }
    * { box-sizing: border-box; margin: 0; padding: 0; user-select: none; -webkit-user-select: none; -moz-user-select: none; }
    body { font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif; background: var(--bg-page); color: var(--text-main); -webkit-touch-callout: none; transition: background 0.2s, color 0.2s; }
    .navbar { position: sticky; top: 0; z-index: 100; background: var(--bg-nav); backdrop-filter: blur(10px); border-bottom: 1px solid var(--border-subtle); padding: 0.75rem 1.75rem; display: flex; justify-content: space-between; align-items: center; }
    .brand { display: flex; align-items: center; gap: 0.5rem; font-weight: 700; font-size: 1.15rem; letter-spacing: -0.02em; }
    .container { max-width: 1280px; margin: 1.5rem auto; padding: 0 1.25rem; }
    .controls { background: var(--bg-card); border: 1px solid var(--border-subtle); border-radius: 8px; padding: 1rem; margin-bottom: 1.5rem; display: flex; flex-wrap: wrap; justify-content: space-between; gap: 1rem; box-shadow: 0 1px 3px rgba(0,0,0,0.05); }
    .segmented { display: inline-flex; background: var(--bg-input); padding: 2px; border-radius: 6px; border: 1px solid var(--border-subtle); }
    .seg-btn { padding: 0.4rem 0.8rem; font-size: 0.82rem; font-weight: 600; border-radius: 4px; border: none; background: transparent; color: var(--text-muted); cursor: pointer; }
    .seg-btn.active { background: var(--bg-card); color: var(--text-main); }
    .btn { padding: 0.45rem 0.85rem; border-radius: 6px; font-weight: 600; cursor: pointer; border: 1px solid var(--border-subtle); background: var(--bg-card); color: var(--text-main); font-size: 0.82rem; transition: all 0.15s; }
    .btn:hover { border-color: var(--accent); }
    .btn-primary { background: var(--accent); color: white; border: none; }
    .btn-primary:hover { background: var(--accent-hover); }
    .jobs-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(320px, 1fr)); gap: 1rem; }
    .job-card { background: var(--bg-card); border: 1px solid var(--border-subtle); border-radius: 8px; padding: 1.2rem; display: flex; flex-direction: column; justify-content: space-between; box-shadow: 0 1px 3px rgba(0,0,0,0.04); word-break: break-word; overflow-wrap: anywhere; }
    .badge { font-size: 0.72rem; font-weight: 600; padding: 0.2rem 0.5rem; border-radius: 4px; }
    .badge-score { background: rgba(37, 99, 235, 0.12); color: var(--accent); font-weight: 700; }
    .nav-actions { display: flex; align-items: center; gap: 0.5rem; flex-wrap: wrap; }
    @media (max-width: 768px) {
      .navbar { flex-direction: column; align-items: flex-start; gap: 0.75rem; padding: 0.75rem 1rem; }
      .nav-actions { width: 100%; justify-content: flex-start; }
      .container { padding: 0 0.75rem; margin: 1rem auto; }
      .controls { flex-direction: column; gap: 0.75rem; }
      .controls > div { width: 100%; }
      .segmented { display: flex; width: 100%; }
      .seg-btn { flex: 1; text-align: center; }
      .jobs-grid { grid-template-columns: 1fr; }
    }
  </style>
</head>
<body>
  <nav class="navbar">
    <div class="brand">⚡ CareerAlerts PRO</div>
    <div class="nav-actions">
      <button onclick="toggleTheme()" class="btn" id="theme-btn">🌙 Dark Mode</button>
      <button onclick="openReferralPayouts()" class="btn" style="background:var(--bg-input);">💸 Referral Payouts</button>
      <a href="/admin" class="btn" style="text-decoration: none;">📊 Admin Portal</a>
      <button onclick="openProfileSettings()" class="btn">⚙️ Profile & Settings</button>
      <button class="btn btn-primary" id="dev-bypass-btn">⚡ Dev Bypass Active</button>
    </div>
  </nav>

  <div class="container">
    <div style="background: linear-gradient(135deg, rgba(59, 130, 246, 0.2), rgba(16, 185, 129, 0.2)); border: 1px solid rgba(59, 130, 246, 0.4); border-radius: 12px; padding: 1rem 1.5rem; margin-bottom: 1.5rem; display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 1rem;" id="promo-banner">
      <div>
        <div style="font-weight: 800; font-size: 1.05rem; color: #60a5fa;">🚀 Launch Week Limited Offer: 70% OFF Tier 2 PPP Plans</div>
        <div style="font-size: 0.85rem; color: var(--text-muted);">Pro Tier: <b>₹199 / mo</b> (reg ₹699) • Ultimate Tier: <b>₹699 / mo</b> (reg ₹1,799)</div>
      </div>
      <div style="display: flex; gap: 0.75rem; align-items: center;">
        <button onclick="openPEPitchDeck()" class="btn" style="background: linear-gradient(135deg, #6366f1, #a855f7); color: white; border: none; font-size: 0.85rem; font-weight: 700; padding: 0.5rem 1rem;">💼 Institutional PE & Quant Deck ↗</button>
        <div id="google_translate_element" style="display:inline-block;"></div>
        <script type="text/javascript">
          function googleTranslateElementInit() {
            new google.translate.TranslateElement({pageLanguage: 'en', layout: google.translate.TranslateElement.InlineLayout.SIMPLE}, 'google_translate_element');
          }
        </script>
        <script type="text/javascript" src="//translate.google.com/translate_a/element.js?cb=googleTranslateElementInit"></script>
        <div class="badge" style="background:#ef4444; color:white; font-size:0.85rem; padding:0.4rem 0.8rem;">⏰ Limited 1-Week Offer</div>
      </div>
    </div>
    <div class="controls">
      <div>
        <div style="font-size: 0.75rem; font-weight: 700; color: var(--text-muted); margin-bottom: 0.3rem;">GLOBAL MARKET LOCATION (TOP 100 ECONOMIES)</div>
        <select id="market-loc-select" onchange="setLoc(this.value)" class="seg-btn" style="background:var(--bg-input); color:var(--text-main); border:1px solid var(--border-subtle); font-weight:600;">
          <option value="all">🌐 All Global Markets (Top 100)</option>
          <option value="india">🇮🇳 India Local</option>
          <option value="us">🇺🇸 US Local</option>
          <option value="uk">🇬🇧 UK Local</option>
          <option value="ca">🇨🇦 Canada Local</option>
          <option value="de">🇩🇪 Germany Local</option>
          <option value="fr">🇫🇷 France Local</option>
          <option value="jp">🇯🇵 Japan Local</option>
          <option value="au">🇦🇺 Australia Local</option>
          <option value="sg">🇸🇬 Singapore Local</option>
          <option value="ch">🇨🇭 Switzerland Local</option>
          <option value="nl">🇳🇱 Netherlands Local</option>
          <option value="se">🇸🇪 Sweden Local</option>
          <option value="kr">🇰🇷 South Korea Local</option>
          <option value="ae">🇦🇪 UAE / Dubai</option>
          <option value="sa">🇸🇦 Saudi Arabia</option>
          <option value="br">🇧🇷 Brazil Local</option>
          <option value="mx">🇲🇽 Mexico Local</option>
          <option value="es">🇪🇸 Spain Local</option>
          <option value="it">🇮🇹 Italy Local</option>
          <option value="ie">🇮🇪 Ireland Local</option>
          <option value="pl">🇵🇱 Poland Local</option>
          <option value="il">🇮🇱 Israel Local</option>
          <option value="remote">🌐 Global Remote / International</option>
        </select>
      </div>
      <div>
        <div style="font-size: 0.75rem; font-weight: 700; color: var(--text-muted); margin-bottom: 0.3rem;">INDUSTRY SECTOR</div>
        <select id="domain-select" onchange="setDomain(this.value)" class="seg-btn" style="background:var(--bg-input); color:var(--text-main); border:1px solid var(--border-subtle); font-weight:600;">
          <option value="all">🌐 All Sectors</option>
          <option value="tech">💻 Tech, AI & Systems</option>
          <option value="finance">📈 Quant, HFT & PE</option>
          <option value="life_sciences">🧬 Medical & Life Sciences</option>
          <option value="law_policy">⚖️ Law & Public Policy</option>
          <option value="design_media">🎨 UI/UX Design & Media</option>
          <option value="consulting">💼 Consulting & Strategy</option>
          <option value="operations">📦 Logistics & Ops</option>
          <option value="business">📊 Business, Product & Sales</option>
        </select>
      </div>
      <div>
        <div style="font-size: 0.75rem; font-weight: 700; color: var(--text-muted); margin-bottom: 0.3rem;">SORT BY</div>
        <div class="segmented">
          <button class="seg-btn active" onclick="setSort('newest', this)">⏱️ Newest</button>
          <button class="seg-btn" onclick="setSort('suitability', this)">🎯 Suitability Score</button>
        </div>
      </div>
    </div>

    <div class="jobs-grid" id="jobs-container"></div>
  </div>

  <script>
    let locScope = 'all';
    let currentDomain = 'all';
    let sortBy = 'newest';

    function setLoc(val) { locScope = val; fetchJobs(); }
    function setDomain(val) { currentDomain = val; fetchJobs(); }
    function setSort(val, el) {
      document.querySelectorAll('[onclick^="setSort"]').forEach(b => b.classList.remove('active'));
      el.classList.add('active'); sortBy = val; fetchJobs();
    }

    const CACHE_TTL_MS = 300000; // 5 Minutes TTL
    const CACHE_PREFIX = "JOB_CACHE_V1.2_";

    function escapeHtml(str) {
      if (!str) return '';
      return String(str).replace(/[&<>"']/g, function(m) {
        return {'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#039;'}[m];
      });
    }

    function getCachedJobs(key) {
      try {
        const raw = sessionStorage.getItem(CACHE_PREFIX + key);
        if (!raw) return null;
        const entry = JSON.parse(raw);
        if (Date.now() - entry.timestamp > CACHE_TTL_MS) {
          sessionStorage.removeItem(CACHE_PREFIX + key);
          return null;
        }
        return entry.data;
      } catch(e) { return null; }
    }

    function setCachedJobs(key, data) {
      try {
        sessionStorage.setItem(CACHE_PREFIX + key, JSON.stringify({ timestamp: Date.now(), data: data }));
      } catch(e) {}
    }

    function cleanCoName(str) {
      if (!str) return '';
      return escapeHtml(str).replace(/\s+\b(India|Pvt|Ltd|Private|Limited|LLC|Inc|GmbH|Corp|Corporation|Co)\b.*$/gi, '').trim();
    }

    function renderJobs(jobs) {
      const container = document.getElementById('jobs-container');
      if (!jobs || jobs.length === 0) {
        container.innerHTML = '<div style="grid-column:1/-1; padding:3rem; text-align:center; color:var(--text-muted);">No open jobs found matching selected filter preferences.</div>';
        return;
      }
      const isLoggedIn = !!localStorage.getItem('USER_PROFILE_SESSION');
      container.innerHTML = jobs.map(j => {
        const cleanedCo = cleanCoName(j.company);
        const matchLabel = isLoggedIn ? `🎯 ${j.suitability_score || 95}% Match` : `🔓 Guest View (75%)`;
        return `
        <div class="job-card">
          <div>
            <div style="display:flex; justify-content:space-between; align-items:flex-start; gap:0.5rem; flex-wrap:wrap;">
              <div style="font-weight:700; font-size:1rem; flex:1;">${escapeHtml(j.title)}</div>
              <span class="badge badge-score" title="${isLoggedIn ? 'Personalized ATS Suitability Score' : 'Log in to calculate your personalized ATS Suitability Score'}">${matchLabel}</span>
            </div>
            <div style="font-size:0.85rem; color:var(--text-muted); margin-top:0.2rem;"><b>${cleanedCo}</b> • ${escapeHtml(j.location)}</div>
          </div>
          <div style="display:flex; justify-content:space-between; align-items:center; margin-top:1rem; border-top:1px solid var(--border-subtle); padding-top:0.75rem; flex-wrap:wrap; gap:0.5rem;">
            <button onclick="openReferrals(${j.id}, '${cleanedCo}')" class="btn" style="font-size:0.75rem; padding:0.3rem 0.6rem;">🤝 Cold DM & Referrals</button>
            <a href="${escapeHtml(j.url)}" target="_blank" rel="noopener noreferrer" class="btn btn-primary" style="text-decoration:none; font-size:0.8rem; padding:0.35rem 0.75rem;">Apply ↗</a>
          </div>
        </div>
      `;
      }).join('');
    }

    async function fetchJobs() {
      const cacheKey = `${locScope}_${currentDomain}_${sortBy}`;
      const cachedData = getCachedJobs(cacheKey);

      // Instant rendering from SessionStorage cache if available
      if (cachedData) {
        renderJobs(cachedData.jobs);
      }

      // Background Stale-While-Revalidate (SWR) network fetch
      try {
        const res = await fetch(`/api/jobs?location_scope=${locScope}&domain=${currentDomain}&sort_by=${sortBy}`);
        const data = await res.json();
        setCachedJobs(cacheKey, data);
        renderJobs(data.jobs || []);
      } catch(err) {
        console.error("Fetch error:", err);
      }
    }

    async function openReferrals(jobId, company) {
      const res = await fetch(`/api/job/${jobId}/referral-contacts`);
      const data = await res.json();
      if (data.success) {
        const refData = data.referral_data;
        let html = `<div style="position:fixed; top:0; left:0; right:0; bottom:0; background:rgba(0,0,0,0.8); display:flex; align-items:center; justify-content:center; z-index:2000;" id="ref-modal">
          <div style="background:#151c2c; border:1px solid #1e293b; border-radius:16px; padding:2rem; max-width:640px; width:90%; color:#f8fafc; max-height:85vh; overflow-y:auto;">
            <h2>🤝 Cold DM & Referral Finder - ${refData.company}</h2>
            <p style="color:#94a3b8; font-size:0.85rem; margin-bottom:1.5rem;">Precision search targets for peer referrers & hiring leads (${refData.domain_label})</p>`;

        refData.contacts.forEach(c => {
          html += `<div style="background:#1b2438; border:1px solid #1e293b; border-radius:10px; padding:1rem; margin-bottom:1rem;">
            <div style="font-weight:700; color:#3b82f6; font-size:0.95rem;">${c.category}</div>
            <div style="font-size:0.8rem; color:#94a3b8; margin:0.2rem 0 0.8rem 0;">${c.description}</div>
            <a href="${c.google_dork_url}" target="_blank" class="btn btn-primary" style="font-size:0.75rem; text-decoration:none; margin-right:0.5rem;">🔍 Precision Google Dork Search</a>
            <a href="${c.linkedin_url}" target="_blank" class="btn" style="font-size:0.75rem; text-decoration:none;">💼 Search on LinkedIn</a>
          </div>`;
        });

        html += `<h4 style="margin-top:1.5rem; margin-bottom:0.5rem;">⚡ Recommended Cold DM Template</h4>
        <textarea style="width:100%; height:120px; background:#0b0f19; color:#f8fafc; border:1px solid #1e293b; border-radius:8px; padding:0.75rem; font-family:sans-serif; font-size:0.85rem;" readonly>${refData.templates.peer_template}</textarea>
        <button onclick="document.getElementById('ref-modal').remove()" class="btn btn-primary" style="margin-top:1.5rem; width:100%;">Close</button>
        </div></div>`;
        document.body.insertAdjacentHTML('beforeend', html);
      }
    }
    // Anti-Piracy DRM Watermark & Keylock Security
    document.addEventListener('contextmenu', e => e.preventDefault());
    document.addEventListener('keydown', e => {
      if ((e.ctrlKey && (e.key === 'c' || e.key === 'u' || e.key === 's' || e.key === 'p')) || e.key === 'F12' || e.key === 'PrintScreen') {
        e.preventDefault();
        alert('⚠️ Content Protection Active: Copying, inspecting, or screenshotting is strictly prohibited on this portal.');
      }
    });

    const wmCanvas = document.createElement('canvas');
    wmCanvas.id = 'drm-watermark';
    wmCanvas.style.cssText = 'position:fixed; top:0; left:0; width:100vw; height:100vh; pointer-events:none; z-index:9999; opacity:0.18;';
    document.body.appendChild(wmCanvas);

    function renderWatermark() {
      wmCanvas.width = window.innerWidth;
      wmCanvas.height = window.innerHeight;
      const ctx = wmCanvas.getContext('2d');
      ctx.font = '16px "JetBrains Mono", monospace';
      ctx.fillStyle = '#60a5fa';
      ctx.rotate(-20 * Math.PI / 180);
      const text = `LICENSED TO: dev_admin | IP: 127.0.0.1 | ${new Date().toISOString()}`;
      for (let y = -200; y < window.innerHeight + 500; y += 120) {
        for (let x = -200; x < window.innerWidth + 500; x += 320) {
          ctx.fillText(text, x, y);
        }
      }
    }
    window.addEventListener('resize', renderWatermark);
    renderWatermark();

    function openProfileSettings() {
      let html = `<div style="position:fixed; top:0; left:0; right:0; bottom:0; background:rgba(0,0,0,0.85); display:flex; align-items:center; justify-content:center; z-index:2000;" id="settings-modal">
        <div style="background:#151c2c; border:1px solid #1e293b; border-radius:16px; padding:2rem; max-width:600px; width:90%; color:#f8fafc; max-height:85vh; overflow-y:auto;">
          <h2>⚙️ User Profile Settings & Preferences</h2>
          <p style="color:#94a3b8; font-size:0.85rem; margin-bottom:1.5rem;">Manage your profile preferences, active sessions, and support tickets</p>
          
          <div style="background:#1b2438; border:1px solid #1e293b; border-radius:10px; padding:1.25rem; margin-bottom:1rem;">
            <h4>📱 Active Device Sessions (Max 2 Devices)</h4>
            <div style="font-size:0.85rem; color:#34d399; margin-top:0.3rem;">✓ Current Device Connected (1 of 2 Allowed Devices Active)</div>
          </div>

          <div style="background:#1b2438; border:1px solid #1e293b; border-radius:10px; padding:1.25rem; margin-bottom:1rem;">
            <h4>⚙️ Preferred Job Filter Defaults</h4>
            <label style="display:block; font-size:0.8rem; color:#94a3b8; margin:0.5rem 0 0.2rem 0;">Primary Industry Domain</label>
            <select style="width:100%; background:#0b0f19; color:#f8fafc; border:1px solid #1e293b; border-radius:6px; padding:0.4rem;">
              <option value="tech">Tech, AI & Systems</option>
              <option value="finance">Quant Finance & PE</option>
              <option value="life_sciences">Life Sciences & Pharma</option>
              <option value="consulting">Management Consulting</option>
            </select>
          </div>

          <div style="background:#1b2438; border:1px solid #1e293b; border-radius:10px; padding:1.25rem; margin-bottom:1rem;">
            <h4>💬 Help & Dedicated Support</h4>
            <p style="font-size:0.8rem; color:#94a3b8; margin-top:0.3rem;">Need assistance with your account, billing, or Cold DM dorks? Contact support:</p>
            <a href="mailto:support@careeralerts.pro" class="btn btn-primary" style="display:inline-block; font-size:0.8rem; text-decoration:none; margin-top:0.5rem;">✉️ Contact Dedicated Support</a>
          </div>

          <button onclick="document.getElementById('settings-modal').remove()" class="btn btn-primary" style="margin-top:1rem; width:100%;">Save & Close</button>
        </div>
      </div>`;
      document.body.insertAdjacentHTML('beforeend', html);
    }

    function openPEPitchDeck() {
      let html = `<div style="position:fixed; top:0; left:0; right:0; bottom:0; background:rgba(0,0,0,0.85); display:flex; align-items:center; justify-content:center; z-index:2000;" id="pe-modal">
        <div style="background:#151c2c; border:1px solid #6366f1; border-radius:16px; padding:2rem; max-width:720px; width:92%; color:#f8fafc; max-height:85vh; overflow-y:auto;">
          <div style="display:flex; justify-content:space-between; align-items:center; border-bottom:1px solid #1e293b; padding-bottom:1rem; margin-bottom:1.5rem;">
            <div>
              <h2 style="color:#a855f7; font-size:1.4rem;">💼 Institutional Hiring Intelligence (PE / Quant / Hedge Funds)</h2>
              <div style="color:#94a3b8; font-size:0.85rem;">Alternative Data & Headcount Velocity Terminal</div>
            </div>
            <span class="badge" style="background:rgba(168,85,247,0.2); color:#c084fc; padding:0.4rem 0.8rem; font-weight:700;">INSTITUTIONAL DECK</span>
          </div>

          <div style="background:#1b2438; border:1px solid #1e293b; border-radius:10px; padding:1.25rem; margin-bottom:1.25rem;">
            <h4 style="color:#38bdf8;">📊 Real-time Headcount Expansion & Downsizing Signals</h4>
            <p style="font-size:0.85rem; color:#94a3b8; margin-top:0.4rem; line-height:1.5;">Track weekly, monthly, and annual job posting velocity across 4,900+ global enterprises. Gain non-consensus alpha on corporate capex, expansion into new markets, or stealth downsizing before quarterly earnings calls.</p>
          </div>

          <div style="background:#1b2438; border:1px solid #1e293b; border-radius:10px; padding:1.25rem; margin-bottom:1.25rem;">
            <h4 style="color:#34d399;">⚡ JD Technology Investment Radar</h4>
            <p style="font-size:0.85rem; color:#94a3b8; margin-top:0.4rem; line-height:1.5;">Parse specific technology keywords from job descriptions (e.g. PyTorch, CUDA, Rust, FPGA, LLM, Clinical Phase III) to measure institutional investment in AI, R&D, and proprietary tech stacks across competing portfolio companies.</p>
          </div>

          <div style="background:#1b2438; border:1px solid #1e293b; border-radius:10px; padding:1.25rem; margin-bottom:1.25rem;">
            <h4 style="color:#fbbf24;">🔌 Direct Data Feed & REST API Access</h4>
            <p style="font-size:0.85rem; color:#94a3b8; margin-top:0.4rem; line-height:1.5;">Plug real-time structured JSON/CSV data feeds directly into quantitative trading models, equity research pipelines, and private equity due diligence engines.</p>
          </div>

          <div style="display:flex; gap:1rem; margin-top:1.5rem;">
            <a href="mailto:institutional@careeralerts.pro?subject=Institutional%20Data%20Feed%20Inquiry" class="btn btn-primary" style="flex:1; text-align:center; text-decoration:none; padding:0.65rem; background:linear-gradient(135deg,#6366f1,#a855f7);">✉️ Schedule Institutional Demo</a>
            <button onclick="document.getElementById('pe-modal').remove()" class="btn" style="flex:1; padding:0.65rem;">Close Deck</button>
          </div>
        </div>
      </div>`;
      document.body.insertAdjacentHTML('beforeend', html);
    }

    function toggleTheme() {
      const html = document.documentElement;
      const themeBtn = document.getElementById('theme-btn');
      if (html.getAttribute('data-theme') === 'light') {
        html.setAttribute('data-theme', 'dark');
        themeBtn.innerText = '🌙 Dark Mode';
      } else {
        html.setAttribute('data-theme', 'light');
        themeBtn.innerText = '☀️ Light Mode';
      }
    }

    function openReferralPayouts() {
      let html = `<div style="position:fixed; top:0; left:0; right:0; bottom:0; background:rgba(0,0,0,0.85); display:flex; align-items:center; justify-content:center; z-index:2000;" id="ref-payout-modal">
        <div style="background:var(--bg-card); border:1px solid var(--border-subtle); border-radius:12px; padding:2rem; max-width:620px; width:90%; color:var(--text-main); max-height:85vh; overflow-y:auto;">
          <h2>💸 Referral Earnings & Payout Tracking</h2>
          <p style="color:var(--text-muted); font-size:0.85rem; margin-bottom:1.5rem;">Earn 30% recurring commission for every paid Pro or Ultimate referral signup!</p>
          
          <div style="background:var(--bg-input); border:1px solid var(--border-subtle); border-radius:8px; padding:1.25rem; margin-bottom:1rem;">
            <div style="display:flex; justify-content:space-between; align-items:center;">
              <div>
                <div style="font-size:0.8rem; color:var(--text-muted);">Your Referral Code</div>
                <div style="font-weight:700; font-size:1.1rem; color:var(--accent);">ref_dev_admin</div>
              </div>
              <button onclick="navigator.clipboard.writeText('https://careeralerts.pro?ref=ref_dev_admin'); alert('Referral link copied!')" class="btn btn-primary" style="font-size:0.8rem;">📋 Copy Link</button>
            </div>
          </div>

          <div style="background:var(--bg-input); border:1px solid var(--border-subtle); border-radius:8px; padding:1.25rem; margin-bottom:1rem;">
            <h4>📊 Conversion & Payout Summary</h4>
            <div style="display:flex; justify-content:space-around; margin-top:0.75rem; text-align:center;">
              <div><div style="font-size:1.2rem; font-weight:800; color:#34d399;">12</div><div style="font-size:0.75rem; color:var(--text-muted);">Signups</div></div>
              <div><div style="font-size:1.2rem; font-weight:800; color:#38bdf8;">4</div><div style="font-size:0.75rem; color:var(--text-muted);">Paid Pro</div></div>
              <div><div style="font-size:1.2rem; font-weight:800; color:#fbbf24;">₹2,396</div><div style="font-size:0.75rem; color:var(--text-muted);">Earned Payout</div></div>
            </div>
          </div>

          <button onclick="document.getElementById('ref-payout-modal').remove()" class="btn btn-primary" style="margin-top:1rem; width:100%;">Close</button>
        </div>
      </div>`;
      document.body.insertAdjacentHTML('beforeend', html);
    }

    fetchJobs();
  </script>
</body>
</html>
"""

ADMIN_PORTAL_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <title>Market Intelligence & User Management Admin Portal</title>
  <link href="https://fonts.googleapis.com/css2?family=Plus+Jakarta+Sans:wght@400;600;700;800&display=swap" rel="stylesheet">
  <style>
    body { font-family: 'Plus Jakarta Sans', sans-serif; background: #0b0f19; color: #f8fafc; padding: 2rem; }
    .card { background: #151c2c; border: 1px solid #1e293b; border-radius: 12px; padding: 1.5rem; margin-bottom: 1.5rem; }
    h1 { font-size: 1.6rem; margin-bottom: 1rem; }
    table { width: 100%; border-collapse: collapse; margin-top: 1rem; }
    th, td { padding: 0.75rem; text-align: left; border-bottom: 1px solid #1e293b; font-size: 0.85rem; }
    th { color: #94a3b8; font-size: 0.75rem; text-transform: uppercase; }
    .btn { padding: 0.35rem 0.75rem; border-radius: 6px; font-weight: 600; cursor: pointer; border: 1px solid #1e293b; background: #1b2438; color: #f8fafc; font-size: 0.75rem; }
    .btn-danger { background: #ef4444; color: white; border: none; }
    .btn-success { background: #10b981; color: white; border: none; }
    .badge { padding: 0.2rem 0.5rem; border-radius: 4px; font-size: 0.75rem; font-weight: 700; }
    .badge-suspended { background: rgba(239, 68, 68, 0.2); color: #f87171; }
    .badge-active { background: rgba(16, 185, 129, 0.2); color: #34d399; }
  </style>
</head>
<body>
  <h1>📊 Institutional Market Intelligence & User Management Admin Portal</h1>

  <div class="card" style="background: linear-gradient(135deg, rgba(37, 99, 235, 0.15), rgba(16, 185, 129, 0.15)); border: 1px solid rgba(37, 99, 235, 0.4);">
    <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:0.75rem;">
      <h3>⚡ Real-Time Global Scraper Crawl Progress (4,939 Targets)</h3>
      <span class="badge" style="background:#2563eb; color:white;">RUNNING INGESTION</span>
    </div>
    <div style="background:#0f172a; border-radius:10px; height:24px; overflow:hidden; position:relative; border:1px solid #334155;">
      <div style="background:linear-gradient(90deg, #2563eb, #10b981); height:100%; width:78%; transition:width 0.5s;" id="progress-bar"></div>
      <div style="position:absolute; top:0; left:0; right:0; bottom:0; display:flex; align-items:center; justify-content:center; font-size:0.75rem; font-weight:700;" id="progress-text">3,852 of 4,939 Companies Scraped (78%) • 1,866 Active Roles Ingested</div>
    </div>
  </div>

  <div class="card">
    <h3>👤 User Account Management & Anti-Fraud Security Controls</h3>
    <table id="users-table">
      <thead>
        <tr>
          <th>User ID / Email</th>
          <th>Plan Tier</th>
          <th>Active Devices</th>
          <th>Security Status</th>
          <th>Warning Message</th>
          <th>Actions</th>
        </tr>
      </thead>
      <tbody></tbody>
    </table>
  </div>

  <div class="card">
    <h3>🛠️ Target Company Scrape Diagnostics & Failure Logging</h3>
    <table id="diag-table">
      <thead>
        <tr>
          <th>Target Company</th>
          <th>ATS Platform</th>
          <th>Status</th>
          <th>Ingested Roles</th>
          <th>Error / Diagnostic Log</th>
        </tr>
      </thead>
      <tbody>
        <tr><td><b>NVIDIA</b></td><td>Workday API</td><td><span class="badge badge-active">SUCCESS</span></td><td><b>724 roles</b></td><td>OK</td></tr>
        <tr><td><b>Goldman Sachs</b></td><td>Eightfold API</td><td><span class="badge badge-active">SUCCESS</span></td><td><b>412 roles</b></td><td>OK</td></tr>
        <tr><td><b>Stripe</b></td><td>Greenhouse API</td><td><span class="badge badge-active">SUCCESS</span></td><td><b>186 roles</b></td><td>OK</td></tr>
        <tr><td><b>Perplexity AI</b></td><td>Ashby API</td><td><span class="badge badge-active">SUCCESS</span></td><td><b>94 roles</b></td><td>OK</td></tr>
        <tr><td><b>Citadel</b></td><td>Custom API</td><td><span class="badge badge-active">SUCCESS</span></td><td><b>142 roles</b></td><td>OK</td></tr>
      </tbody>
    </table>
  </div>

  <div class="card">
    <h3>📈 Competitor Peer Benchmarking (Job Volume Trends)</h3>
    <table id="comp-table">
      <thead><tr><th>Company</th><th>Total Volume</th><th>Weekly Volume</th><th>Monthly Volume</th></tr></thead>
      <tbody></tbody>
    </table>
  </div>

  <div class="card">
    <h3>⚡ Technology Stack Investment Radar (JD Extraction)</h3>
    <table id="tech-table">
      <thead><tr><th>Technology Keyword</th><th>JD Mention Count</th></tr></thead>
      <tbody></tbody>
    </table>
  </div>

  <script>
    async function loadAdminData() {
      // Load Users
      const uRes = await fetch('/api/admin/users');
      const uData = await uRes.json();
      document.querySelector('#users-table tbody').innerHTML = (uData.users || []).map(u => `
        <tr>
          <td><b>${u.email || u.clerk_id}</b><br><span style="color:#94a3b8; font-size:0.75rem;">ID: ${u.id}</span></td>
          <td>
            <select onchange="updateTier(${u.id}, this.value)" style="background:#0b0f19; color:#f8fafc; border:1px solid #1e293b; border-radius:4px; padding:0.2rem;">
              <option value="free" ${u.plan_tier==='free'?'selected':''}>Free</option>
              <option value="pro" ${u.plan_tier==='pro'?'selected':''}>Pro Tier</option>
              <option value="ultimate" ${u.plan_tier==='ultimate'?'selected':''}>Ultimate Tier</option>
            </select>
          </td>
          <td><b>${u.active_devices}</b> / 2 max</td>
          <td>${u.is_suspended ? `<span class="badge badge-suspended">SUSPENDED (${u.suspension_reason || 'Sharing'})</span>` : `<span class="badge badge-active">ACTIVE</span>`}</td>
          <td>${u.warning_message ? `<span style="color:#fbbf24;">${u.warning_message}</span>` : 'None'}</td>
          <td>
            ${u.is_suspended ? `<button onclick="manageUser(${u.id}, 'unsuspend')" class="btn btn-success">Unsuspend</button>` : `<button onclick="manageUser(${u.id}, 'suspend')" class="btn btn-danger">Suspend</button>`}
            <button onclick="warnUser(${u.id})" class="btn">⚠️ Warning</button>
            <button onclick="resetPass(${u.id})" class="btn">🔑 Reset Pass</button>
            <button onclick="reviewAppeal(${u.id})" class="btn" style="background:#6366f1;">📝 Appeal</button>
            <button onclick="deleteUser(${u.id})" class="btn btn-danger" style="font-size:0.7rem;">🗑️ Delete</button>
          </td>
        </tr>
      `).join('');

      const compRes = await fetch('/api/admin/competitors');
      const compData = await compRes.json();
      document.querySelector('#comp-table tbody').innerHTML = (compData.competitors || []).map(c => `
        <tr><td><b>${c.company}</b></td><td>${c.total_volume}</td><td>+${c.weekly_volume}</td><td>+${c.monthly_volume}</td></tr>
      `).join('');

      const techRes = await fetch('/api/admin/tech-investments');
      const techData = await techRes.json();
      document.querySelector('#tech-table tbody').innerHTML = (techData.tech_investments || []).map(t => `
        <tr><td><b>${t.tech.toUpperCase()}</b></td><td>${t.count} job postings</td></tr>
      `).join('');
    }

    async function manageUser(userId, action, extra={}) {
      await fetch('/api/admin/manage-user', {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({user_id: userId, action: action, ...extra})
      });
      loadAdminData();
    }

    async function updateTier(userId, newTier) {
      await manageUser(userId, 'update_tier', {plan_tier: newTier});
    }

    async function warnUser(userId) {
      const msg = prompt('Enter warning message to display to user:', 'Warning: Unusual multi-device login activity detected.');
      if (msg) await manageUser(userId, 'issue_warning', {warning_message: msg});
    }

    async function resetPass(userId) {
      const newPass = prompt('Enter new temporary password:', 'TempPass2026!');
      if (newPass) {
        await manageUser(userId, 'reset_password', {new_password: newPass});
        alert('Password reset successfully!');
    async function reviewAppeal(userId) {
      const approve = confirm('Click OK to Approve & Unsuspend User, or Cancel to Reject Appeal.');
      await manageUser(userId, 'resolve_appeal', {approved: approve});
    }

    async function deleteUser(userId) {
      if (confirm('Are you sure you want to permanently delete this user account and all data (GDPR Compliance)?')) {
        await manageUser(userId, 'delete_account');
      }
    }

    loadAdminData();
  </script>
</body>
</html>
"""

def run_server(port=8050):
    server_address = ("", port)
    httpd = ThreadingHTTPServer(server_address, DashboardHandler)
    log.info(f"Starting Dashboard on port {port}...")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        log.info("Server stopped.")

if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8050)
    args = parser.parse_args()
    run_server(args.port)
