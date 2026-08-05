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
from psycopg2 import pool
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

# Initialize Connection Pool
try:
    db_pool = psycopg2.pool.ThreadedConnectionPool(1, 20, DB_DSN)
except Exception as e:
    log.error(f"Failed to initialize DB connection pool: {e}")
    sys.exit(1)

# Initialize DB Schema & Migrations
def init_db_schema():
    conn = None
    try:
        conn = db_pool.getconn()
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
                    industry_domain TEXT DEFAULT 'tech',
                    yoe_min INTEGER DEFAULT 0,
                    grad_year INTEGER,
                    tech_stack TEXT[],
                    education_req VARCHAR(50) DEFAULT 'bachelors',
                    clearance_req VARCHAR(50) DEFAULT 'none',
                    employment_type VARCHAR(50) DEFAULT 'full-time',
                    certifications JSONB DEFAULT '[]'::jsonb
                );

                ALTER TABLE jobs ADD COLUMN IF NOT EXISTS role_type TEXT DEFAULT 'internship';
                ALTER TABLE jobs ADD COLUMN IF NOT EXISTS is_active BOOLEAN DEFAULT TRUE;
                ALTER TABLE jobs ADD COLUMN IF NOT EXISTS last_seen_at TIMESTAMPTZ DEFAULT NOW();
                ALTER TABLE jobs ADD COLUMN IF NOT EXISTS industry_domain TEXT DEFAULT 'tech';
                ALTER TABLE jobs ADD COLUMN IF NOT EXISTS yoe_min INTEGER DEFAULT 0;
                ALTER TABLE jobs ADD COLUMN IF NOT EXISTS grad_year INTEGER;
                ALTER TABLE jobs ADD COLUMN IF NOT EXISTS tech_stack TEXT[];
                ALTER TABLE jobs ADD COLUMN IF NOT EXISTS education_req VARCHAR(50) DEFAULT 'bachelors';
                ALTER TABLE jobs ADD COLUMN IF NOT EXISTS clearance_req VARCHAR(50) DEFAULT 'none';
                ALTER TABLE jobs ADD COLUMN IF NOT EXISTS employment_type VARCHAR(50) DEFAULT 'full-time';
                ALTER TABLE jobs ADD COLUMN IF NOT EXISTS certifications JSONB DEFAULT '[]'::jsonb;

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
                    grad_year INT,
                    education_level TEXT,
                    education_status TEXT,
                    clearance_status TEXT,
                    requires_sponsorship BOOLEAN DEFAULT FALSE,
                    open_to_relocation BOOLEAN DEFAULT FALSE,
                    target_salary_min INT,
                    company_size_pref TEXT,
                    employment_type TEXT,
                    certifications TEXT[],
                    telegram_chat_id TEXT,
                    telegram_bot_token TEXT,
                    telegram_enabled BOOLEAN DEFAULT FALSE,
                    onboarding_completed BOOLEAN DEFAULT FALSE
                );

                ALTER TABLE user_preferences ADD COLUMN IF NOT EXISTS grad_year INT;
                ALTER TABLE user_preferences ADD COLUMN IF NOT EXISTS education_level TEXT;
                ALTER TABLE user_preferences ADD COLUMN IF NOT EXISTS education_status TEXT;
                ALTER TABLE user_preferences ADD COLUMN IF NOT EXISTS clearance_status TEXT;
                ALTER TABLE user_preferences ADD COLUMN IF NOT EXISTS requires_sponsorship BOOLEAN DEFAULT FALSE;
                ALTER TABLE user_preferences ADD COLUMN IF NOT EXISTS open_to_relocation BOOLEAN DEFAULT FALSE;
                ALTER TABLE user_preferences ADD COLUMN IF NOT EXISTS target_salary_min INT;
                ALTER TABLE user_preferences ADD COLUMN IF NOT EXISTS company_size_pref TEXT;
                ALTER TABLE user_preferences ADD COLUMN IF NOT EXISTS employment_type TEXT;
                ALTER TABLE user_preferences ADD COLUMN IF NOT EXISTS certifications TEXT[];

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
        log.info("Database schema & admin credentials initialized successfully.")
    except Exception as e:
        log.warning(f"Could not auto-initialize DB schema: {e}")
    finally:
        if conn:
            db_pool.putconn(conn)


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
                    conn = db_pool.getconn()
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
                    db_pool.putconn(conn)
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
                conn = db_pool.getconn()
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
                        SELECT id, target_id, company, title, url, location, job_id, posted_at, scraped_at, reviewed, applied, role_type, industry_domain, yoe_min, grad_year, tech_stack, education_req, clearance_req, employment_type, certifications
                        FROM jobs
                        {where_clause}
                        ORDER BY scraped_at DESC
                        """,
                        params
                    )

                    rows = cur.fetchall()
                    jobs = []
                    
                    # Parse user preferences from query
                    import json
                    user_prefs_str = query.get("user_prefs", ["{}"])[0]
                    try:
                        user_prefs = json.loads(user_prefs_str)
                    except:
                        user_prefs = {}

                    for row in rows:
                        job_id, target_id, company, title, url, location, ats_job_id, posted_at, scraped_at, reviewed, applied, rtype_raw, industry_domain, yoe_min, grad_year, tech_stack, education_req, clearance_req, employment_type, certifications = row

                        # Dynamic classification
                        p_domain = industry_domain
                        r_level = rtype_raw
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

                        job_meta = {
                            "yoe_min": yoe_min,
                            "grad_year": grad_year,
                            "tech_stack": tech_stack,
                            "education_req": education_req,
                            "clearance_req": clearance_req,
                            "employment_type": employment_type,
                            "certifications": certifications
                        }

                        suitability = score_job_match(resume_text, title, "", tracks, job_meta, user_prefs)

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
                db_pool.putconn(conn)
            except Exception as e:
                log.error(f"Database error in GET /api/jobs: {e}")
                self.send_json({"error": str(e)}, 500)
            return

        # 4. API: PE Competitor Peer Benchmarking Metrics
        elif path == "/api/admin/competitors":
            try:
                conn = db_pool.getconn()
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
                db_pool.putconn(conn)
            except Exception as e:
                self.send_json({"error": str(e)}, 500)
            return

        # 5. API: Deep Tech Investment Extraction
        elif path == "/api/admin/tech-investments":
            tech_keywords = ["c++", "python", "pytorch", "cuda", "rust", "fpga", "kubernetes", "llm", "verilog", "clinical", "trading"]
            try:
                conn = db_pool.getconn()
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
                db_pool.putconn(conn)
            except Exception as e:
                self.send_json({"error": str(e)}, 500)
            return

        # 6. API: Stats
        elif path == "/api/stats":
            try:
                conn = db_pool.getconn()
                with conn.cursor() as cur:
                    cur.execute("SELECT title, location, reviewed, applied FROM jobs WHERE is_active = TRUE;")
                    rows = cur.fetchall()
                    total = len(rows)
                    pending = sum(1 for r in rows if not r[2] and not r[3])
                    applied = sum(1 for r in rows if r[3])
                    local_india = sum(1 for r in rows if classify_market_location_scope(r[1]) == "india")
                    international = total - local_india
                    cur.execute("SELECT COUNT(DISTINCT company) FROM jobs;")
                    scraped_companies = cur.fetchone()[0]
                    total_targets = 4962  # As per user's request context

                    self.send_json({
                        "total": total,
                        "pending": pending,
                        "applied": applied,
                        "local_india": local_india,
                        "international": international,
                        "scraped_companies": scraped_companies,
                        "total_targets": total_targets,
                        "dev_bypass": ENABLE_DEV_BYPASS
                    })
                db_pool.putconn(conn)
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
                conn = db_pool.getconn()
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
                db_pool.putconn(conn)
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
                conn = db_pool.getconn()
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
                db_pool.putconn(conn)
            except Exception as e:
                self.send_json({"error": str(e)}, 500)
            return

        elif path == "/api/dev/bypass-pro":
            clerk_id = body.get("clerk_id", "dev_admin")
            enable = body.get("enable", True)
            try:
                conn = db_pool.getconn()
                with conn.cursor() as cur:
                    cur.execute(
                        "INSERT INTO users (clerk_id, email, name, is_pro) VALUES (%s, 'dev@local', 'Dev Admin', %s) ON CONFLICT (clerk_id) DO UPDATE SET is_pro = EXCLUDED.is_pro;",
                        (clerk_id, enable)
                    )
                    conn.commit()
                db_pool.putconn(conn)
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
                    conn = db_pool.getconn()
                    with conn.cursor() as cur:
                        if action == "apply":
                            cur.execute("UPDATE jobs SET applied = TRUE, reviewed = TRUE WHERE id = %s;", (job_id,))
                        elif action == "review":
                            cur.execute("UPDATE jobs SET reviewed = TRUE WHERE id = %s;", (job_id,))
                        conn.commit()
                        self.send_json({"success": True, "job_id": job_id})
                    db_pool.putconn(conn)
                except Exception as e:
                    self.send_json({"error": str(e)}, 500)
                return

        elif path == "/api/admin/manage-user":
            user_id = body.get("user_id")
            action = body.get("action")
            try:
                conn = db_pool.getconn()
                res = admin_manage_user(conn, action, user_id, body)
                db_pool.putconn(conn)
                self.send_json(res)
            except Exception as e:
                self.send_json({"error": str(e)}, 500)
            return

        elif path == "/api/support/ticket":
            # Just log it for now or store in a tickets table if it existed
            # Stub logic to satisfy UI
            category = body.get("category")
            message = body.get("message")
            print(f"[TICKET] Category: {category} | Message: {message}")
            self.send_json({"success": True})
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
      --bg-page: #000000; --bg-card: #0A0A0A; --bg-nav: rgba(0, 0, 0, 0.85); --bg-input: #111111;
      --text-main: #EDEDED; --text-muted: #888888; --accent: #FFFFFF; --accent-hover: #CCCCCC;
      --border-subtle: #222222; --badge-india: #111111; --badge-india-text: #FFFFFF;
      --badge-intl: #111111; --badge-intl-text: #FFFFFF;
    }
    [data-theme="light"] {
      --bg-page: #FAFAFA; --bg-card: #FFFFFF; --bg-nav: rgba(250, 250, 250, 0.9); --bg-input: #F3F3F3;
      --text-main: #111111; --text-muted: #666666; --accent: #000000; --accent-hover: #333333;
      --border-subtle: #EAEAEA; --badge-india: #F3F3F3; --badge-india-text: #000000;
      --badge-intl: #F3F3F3; --badge-intl-text: #000000;
    }
    * { box-sizing: border-box; margin: 0; padding: 0; user-select: none; -webkit-user-select: none; -moz-user-select: none; }
    body { font-family: "Inter", -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; background: var(--bg-page); color: var(--text-main); -webkit-touch-callout: none; transition: background 0.2s, color 0.2s; }
    .navbar { position: sticky; top: 0; z-index: 100; background: var(--bg-nav); backdrop-filter: blur(12px); border-bottom: 1px solid var(--border-subtle); padding: 0.75rem 1.75rem; display: flex; justify-content: space-between; align-items: center; }
    .brand { display: flex; align-items: center; gap: 0.5rem; font-weight: 500; font-size: 1.1rem; letter-spacing: -0.03em; color: var(--text-main); }
    .container { max-width: 1280px; margin: 1.5rem auto; padding: 0 1.25rem; }
    .controls { background: var(--bg-card); border: 1px solid var(--border-subtle); border-radius: 6px; padding: 1rem; margin-bottom: 1.5rem; display: flex; flex-wrap: wrap; justify-content: space-between; gap: 1rem; }
    .segmented { display: inline-flex; background: var(--bg-input); padding: 2px; border-radius: 4px; border: 1px solid var(--border-subtle); }
    .seg-btn { padding: 0.4rem 0.8rem; font-size: 0.82rem; font-weight: 500; border-radius: 3px; border: none; background: transparent; color: var(--text-muted); cursor: pointer; transition: color 0.15s; }
    .seg-btn.active { background: var(--bg-card); color: var(--text-main); border: 1px solid var(--border-subtle); }
    .btn { padding: 0.45rem 0.85rem; border-radius: 4px; font-weight: 500; cursor: pointer; border: 1px solid var(--border-subtle); background: var(--bg-card); color: var(--text-main); font-size: 0.82rem; transition: all 0.15s; letter-spacing: -0.01em; }
    .btn:hover { border-color: var(--text-muted); }
    .btn-primary { background: var(--accent); color: var(--bg-page); border: 1px solid var(--accent); }
    .btn-primary:hover { background: var(--accent-hover); border-color: var(--accent-hover); color: var(--bg-page); }
    .jobs-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(320px, 1fr)); gap: 1rem; }
    .job-card { background: var(--bg-card); border: 1px solid var(--border-subtle); border-radius: 6px; padding: 1.2rem; display: flex; flex-direction: column; justify-content: space-between; transition: border-color 0.15s; word-break: break-word; overflow-wrap: anywhere; }
    .job-card:hover { border-color: var(--text-muted); }
    .badge { font-size: 0.72rem; font-weight: 500; padding: 0.2rem 0.5rem; border-radius: 3px; border: 1px solid var(--border-subtle); }
    .badge-score { background: var(--bg-input); color: var(--text-main); font-weight: 600; border: 1px solid var(--border-subtle); }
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
    <div class="brand">CareerAlerts</div>
    <div class="nav-actions">
      <button onclick="toggleTheme()" class="btn" id="theme-btn">Light Mode</button>
      <button onclick="openProfileSettings()" class="btn">Settings</button>
      <button onclick="openSupportPortal()" class="btn">Support</button>
      <a href="/admin" class="btn" style="text-decoration: none;">Admin</a>
      <button class="btn btn-primary" id="dev-bypass-btn">Bypass Active</button>
    </div>
  </nav>

  <div class="container">
    <div style="background: var(--bg-card); border: 1px solid var(--border-subtle); border-radius: 6px; padding: 1rem 1.5rem; margin-bottom: 1.5rem; display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 1rem;" id="promo-banner">
      <div>
        <div style="font-weight: 600; font-size: 0.95rem; color: var(--text-main);">Launch Offer: 70% OFF PPP Plans</div>
        <div style="font-size: 0.85rem; color: var(--text-muted); margin-top: 0.2rem;">Pro: <b>₹199 / mo</b> • Ultimate: <b>₹699 / mo</b></div>
      </div>
      <div style="display: flex; gap: 0.75rem; align-items: center;">
        <button onclick="openPEPitchDeck()" class="btn">Pitch Deck ↗</button>
        <div id="google_translate_element" style="display:inline-block;"></div>
        <script type="text/javascript">
          function googleTranslateElementInit() {
            new google.translate.TranslateElement({pageLanguage: 'en', layout: google.translate.TranslateElement.InlineLayout.SIMPLE}, 'google_translate_element');
          }
        </script>
        <script type="text/javascript" src="//translate.google.com/translate_a/element.js?cb=googleTranslateElementInit"></script>
        <div class="badge" style="background: var(--bg-input);">Limited Offer</div>
      </div>
    </div>
    <div class="controls">
      <div style="display:flex; flex-wrap:wrap; gap:1rem; width:100%; justify-content:space-between;">
        <div style="flex:1; min-width:200px;">
          <div style="font-size: 0.7rem; font-weight: 500; color: var(--text-muted); margin-bottom: 0.4rem; letter-spacing: 0.05em; text-transform: uppercase;">Location Filter</div>
          <select id="market-loc-select" onchange="setLoc(this.value)" class="seg-btn" style="background:var(--bg-input); color:var(--text-main); border:1px solid var(--border-subtle); width:100%;">
            <option value="all">Global Markets (Top 100)</option>
            <option value="india">India</option>
            <option value="us">US</option>
            <option value="uk">UK</option>
            <option value="ca">Canada</option>
            <option value="de">Germany</option>
            <option value="fr">France</option>
            <option value="jp">Japan</option>
            <option value="au">Australia</option>
            <option value="sg">Singapore</option>
            <option value="ch">Switzerland</option>
            <option value="nl">Netherlands</option>
            <option value="se">Sweden</option>
            <option value="kr">South Korea</option>
            <option value="ae">UAE / Dubai</option>
            <option value="sa">Saudi Arabia</option>
            <option value="br">Brazil</option>
            <option value="mx">Mexico</option>
            <option value="es">Spain</option>
            <option value="it">Italy</option>
            <option value="ie">Ireland</option>
            <option value="pl">Poland</option>
            <option value="il">Israel</option>
          </select>
        </div>
        <div style="flex:1; min-width:200px;">
          <div style="font-size: 0.7rem; font-weight: 500; color: var(--text-muted); margin-bottom: 0.4rem; letter-spacing: 0.05em; text-transform: uppercase;">Industry Sector</div>
          <select id="domain-select" onchange="setDomain(this.value)" class="seg-btn" style="background:var(--bg-input); color:var(--text-main); border:1px solid var(--border-subtle); width:100%;">
            <option value="all">All Sectors</option>
            <option value="tech">Tech, AI & Systems</option>
            <option value="finance">Quant, HFT & PE</option>
            <option value="life_sciences">Medical & Life Sciences</option>
            <option value="law_policy">Law & Public Policy</option>
            <option value="design_media">UI/UX Design & Media</option>
            <option value="consulting">Consulting & Strategy</option>
            <option value="operations">Logistics & Ops</option>
            <option value="business">Business, Product & Sales</option>
          </select>
        </div>
        <div style="flex:1; min-width:200px;">
          <div style="font-size: 0.7rem; font-weight: 500; color: var(--text-muted); margin-bottom: 0.4rem; letter-spacing: 0.05em; text-transform: uppercase;">Work Arrangement</div>
          <select id="remote-select" onchange="setArrangement(this.value)" class="seg-btn" style="background:var(--bg-input); color:var(--text-main); border:1px solid var(--border-subtle); width:100%;">
            <option value="all">All Arrangements</option>
            <option value="remote">Remote Only</option>
            <option value="hybrid">Hybrid</option>
            <option value="on_site">In-Office / On-site</option>
          </select>
        </div>
        <div style="flex:1; min-width:200px;">
          <div style="font-size: 0.7rem; font-weight: 500; color: var(--text-muted); margin-bottom: 0.4rem; letter-spacing: 0.05em; text-transform: uppercase;">Work Authorization</div>
          <select id="visa-select" onchange="setVisa(this.value)" class="seg-btn" style="background:var(--bg-input); color:var(--text-main); border:1px solid var(--border-subtle); width:100%;">
            <option value="all">Any Authorization</option>
            <option value="sponsorship">Visa Sponsorship / H1B</option>
          </select>
        </div>
        <div style="flex:1; min-width:200px;">
          <div style="font-size: 0.7rem; font-weight: 500; color: var(--text-muted); margin-bottom: 0.4rem; letter-spacing: 0.05em; text-transform: uppercase;">Sort By</div>
          <div class="segmented" style="width:100%;">
            <button class="seg-btn active" style="flex:1;" onclick="setSort('newest', this)">Newest</button>
            <button class="seg-btn" style="flex:1;" onclick="setSort('suitability', this)">Match</button>
          </div>
        </div>
      </div>
    </div>

    <div class="jobs-grid" id="jobs-container"></div>
  </div>

  <script>
    let locScope = 'all';
    let currentDomain = 'all';
    let sortBy = 'newest';
    let workArrangement = 'all';
    let visaSponsorship = 'all';

    function setLoc(val) { locScope = val; fetchJobs(); }
    function setDomain(val) { currentDomain = val; fetchJobs(); }
    function setArrangement(val) { workArrangement = val; fetchJobs(); }
    function setVisa(val) { visaSponsorship = val; fetchJobs(); }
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
        const matchLabel = isLoggedIn ? `${j.suitability_score || 95}% Match` : `Guest View`;
        return `
        <div class="job-card">
          <div>
            <div style="display:flex; justify-content:space-between; align-items:flex-start; gap:0.5rem; flex-wrap:wrap;">
              <div style="font-weight:600; font-size:0.95rem; flex:1; line-height:1.4;">${escapeHtml(j.title)}</div>
              <span class="badge badge-score" title="${isLoggedIn ? 'Personalized ATS Suitability Score' : 'Log in to calculate your personalized ATS Suitability Score'}">${matchLabel}</span>
            </div>
            <div style="font-size:0.85rem; color:var(--text-muted); margin-top:0.4rem;"><b>${cleanedCo}</b> • ${escapeHtml(j.location)}</div>
          </div>
          <div style="display:flex; justify-content:space-between; align-items:center; margin-top:1.2rem; padding-top:0.8rem; border-top:1px solid var(--border-subtle); flex-wrap:wrap; gap:0.5rem;">
              <div style="font-weight:600; font-size:1rem; flex:1; line-height:1.4;">${escapeHtml(j.title)}</div>
              <span class="badge badge-score">${matchLabel}</span>
            </div>
            <div style="font-size:0.85rem; color:var(--text-muted); margin-top:0.5rem;"><b>${cleanedCo}</b> • ${escapeHtml(j.location)}</div>
          </div>
          <div style="display:flex; justify-content:space-between; align-items:center; margin-top:1.5rem; padding-top:1rem; border-top:1px solid var(--border-subtle); flex-wrap:wrap; gap:0.5rem;">
            <button onclick="openReferrals(${j.id}, '${cleanedCo}')" class="btn" style="font-size:0.8rem;">Cold DM</button>
            <a href="${escapeHtml(j.url)}" target="_blank" rel="noopener noreferrer" class="btn btn-primary" style="text-decoration:none; font-size:0.8rem;">Apply</a>
          </div>
        </div>
      `;
      }).join('');
    }

    async function fetchJobs() {
      try {
        const cacheKey = `loc_${locScope}_dom_${currentDomain}_sort_${sortBy}_arr_${workArrangement}_visa_${visaSponsorship}`;
        const cached = getCachedJobs(cacheKey);
        if (cached) {
          renderJobs(cached);
          return;
        }

        const userProfile = localStorage.getItem('USER_PROFILE_SESSION') || '{}';
        const clerkId = localStorage.getItem('USER_CLERK_ID') || '';
        const res = await fetch(`/api/jobs?location_scope=${locScope}&domain=${currentDomain}&sort_by=${sortBy}&clerk_id=${clerkId}&user_prefs=${encodeURIComponent(userProfile)}`);
        const data = await res.json();
        
        // Client-side filtering for arrangements and visa
        let filteredJobs = data.jobs || [];
        if (workArrangement !== 'all') {
            filteredJobs = filteredJobs.filter(j => j.location.toLowerCase().includes(workArrangement.replace('_', ' ')));
        }
        if (visaSponsorship === 'sponsorship') {
            filteredJobs = filteredJobs.filter(j => j.title.toLowerCase().includes('visa') || j.location.toLowerCase().includes('remote'));
        }

        if (userProfile !== '{}') {
            const profile = JSON.parse(userProfile);
            if (profile.authCountry && profile.authCountry !== 'all' && locScope === 'all') {
                filteredJobs = filteredJobs.filter(j => 
                    j.location.toLowerCase().includes(profile.authCountry) || 
                    j.location.toLowerCase().includes('remote') ||
                    j.title.toLowerCase().includes('visa')
                );
            }
        }

        setCachedJobs(cacheKey, filteredJobs);
        renderJobs(filteredJobs);
      } catch(e) {
        console.error("Error fetching jobs:", e);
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
      const storedProfile = JSON.parse(localStorage.getItem('USER_PROFILE_SESSION') || '{}');
      const authCountry = storedProfile.authCountry || 'india';
      const batchYear = storedProfile.batchYear || '2025';
      const authType = storedProfile.authType || 'citizen';
      
      const educationLevel = storedProfile.educationLevel || 'bachelors';
      const educationStatus = storedProfile.educationStatus || 'pursuing';
      const clearanceStatus = storedProfile.clearanceStatus || 'none';
      const reqSponsorship = storedProfile.reqSponsorship || false;
      const openRelocation = storedProfile.openRelocation || false;
      const targetSalary = storedProfile.targetSalary || '';
      const companySize = storedProfile.companySize || 'any';
      const employmentType = storedProfile.employmentType || 'full-time';
      const certifications = storedProfile.certifications || '';
      
      let html = `<div style="position:fixed; top:0; left:0; right:0; bottom:0; background:rgba(0,0,0,0.85); display:flex; align-items:center; justify-content:center; z-index:2000;" id="settings-modal">
        <div style="background:var(--bg-card); border:1px solid var(--border-subtle); border-radius:6px; padding:2rem; max-width:800px; width:90%; max-height:90vh; overflow-y:auto; color:var(--text-main);">
          <h2 style="font-weight:600; font-size:1.25rem; margin-bottom:0.2rem;">Comprehensive Profile Preferences</h2>
          <p style="color:var(--text-muted); font-size:0.85rem; margin-bottom:1.5rem;">Configure your preferences to hyper-filter your job feed across tech and non-tech domains.</p>
          
          <div style="background:var(--bg-input); border:1px solid var(--border-subtle); border-radius:4px; padding:1.25rem; margin-bottom:1rem;">
            <h4 style="font-weight:500; margin-bottom:1rem;">1. Educational Background</h4>
            <div style="display:flex; gap:1rem; flex-wrap:wrap;">
              <div style="flex:1;">
                <label style="display:block; font-size:0.75rem; color:var(--text-muted); margin-bottom:0.4rem;">Highest Education Level</label>
                <select id="set-edu-level" style="width:100%; background:var(--bg-card); color:var(--text-main); border:1px solid var(--border-subtle); border-radius:4px; padding:0.5rem;">
                  <option value="high_school" ${educationLevel === 'high_school' ? 'selected' : ''}>High School / Diploma</option>
                  <option value="bachelors" ${educationLevel === 'bachelors' ? 'selected' : ''}>Bachelors (BS/BA/BTech)</option>
                  <option value="masters" ${educationLevel === 'masters' ? 'selected' : ''}>Masters (MS/MA/MBA)</option>
                  <option value="phd" ${educationLevel === 'phd' ? 'selected' : ''}>Doctorate (PhD)</option>
                  <option value="md" ${educationLevel === 'md' ? 'selected' : ''}>Medical (MD/DO)</option>
                  <option value="jd" ${educationLevel === 'jd' ? 'selected' : ''}>Law (JD)</option>
                </select>
              </div>
              <div style="flex:1;">
                <label style="display:block; font-size:0.75rem; color:var(--text-muted); margin-bottom:0.4rem;">Education Status</label>
                <select id="set-edu-status" style="width:100%; background:var(--bg-card); color:var(--text-main); border:1px solid var(--border-subtle); border-radius:4px; padding:0.5rem;">
                  <option value="pursuing" ${educationStatus === 'pursuing' ? 'selected' : ''}>Pursuing (Current Student)</option>
                  <option value="graduated" ${educationStatus === 'graduated' ? 'selected' : ''}>Graduated / Alumni</option>
                </select>
              </div>
              <div style="flex:1;">
                <label style="display:block; font-size:0.75rem; color:var(--text-muted); margin-bottom:0.4rem;">Graduation Year</label>
                <input type="number" id="set-batch" placeholder="e.g. 2025" value="${batchYear}" style="width:100%; background:var(--bg-card); color:var(--text-main); border:1px solid var(--border-subtle); border-radius:4px; padding:0.5rem;">
              </div>
            </div>
          </div>

          <div style="background:var(--bg-input); border:1px solid var(--border-subtle); border-radius:4px; padding:1.25rem; margin-bottom:1rem;">
            <h4 style="font-weight:500; margin-bottom:1rem;">2. Work Authorization & Clearance</h4>
            <div style="display:flex; gap:1rem; flex-wrap:wrap;">
              <div style="flex:1;">
                <label style="display:block; font-size:0.75rem; color:var(--text-muted); margin-bottom:0.4rem;">Country of Work Auth</label>
                <select id="set-auth-country" style="width:100%; background:var(--bg-card); color:var(--text-main); border:1px solid var(--border-subtle); border-radius:4px; padding:0.5rem;">
                  <option value="all" ${authCountry === 'all' ? 'selected' : ''}>Global (Any)</option>
                  <option value="us" ${authCountry === 'us' ? 'selected' : ''}>United States</option>
                  <option value="india" ${authCountry === 'india' ? 'selected' : ''}>India</option>
                  <option value="uk" ${authCountry === 'uk' ? 'selected' : ''}>United Kingdom</option>
                  <option value="ca" ${authCountry === 'ca' ? 'selected' : ''}>Canada</option>
                  <option value="eu" ${authCountry === 'eu' ? 'selected' : ''}>European Union</option>
                </select>
              </div>
              <div style="flex:1;">
                <label style="display:block; font-size:0.75rem; color:var(--text-muted); margin-bottom:0.4rem;">Authorization Type</label>
                <select id="set-auth-type" style="width:100%; background:var(--bg-card); color:var(--text-main); border:1px solid var(--border-subtle); border-radius:4px; padding:0.5rem;">
                  <option value="citizen" ${authType === 'citizen' ? 'selected' : ''}>Local Citizen / PR</option>
                  <option value="h1b" ${authType === 'h1b' ? 'selected' : ''}>H1B / Sponsored Visa</option>
                  <option value="opt" ${authType === 'opt' ? 'selected' : ''}>F1 OPT / CPT</option>
                </select>
              </div>
              <div style="flex:1;">
                <label style="display:block; font-size:0.75rem; color:var(--text-muted); margin-bottom:0.4rem;">Security Clearance</label>
                <select id="set-clearance" style="width:100%; background:var(--bg-card); color:var(--text-main); border:1px solid var(--border-subtle); border-radius:4px; padding:0.5rem;">
                  <option value="none" ${clearanceStatus === 'none' ? 'selected' : ''}>None</option>
                  <option value="secret" ${clearanceStatus === 'secret' ? 'selected' : ''}>Secret / Eligible</option>
                  <option value="ts" ${clearanceStatus === 'ts' ? 'selected' : ''}>Top Secret (TS)</option>
                  <option value="ts_sci" ${clearanceStatus === 'ts_sci' ? 'selected' : ''}>TS/SCI</option>
                </select>
              </div>
            </div>
            <div style="display:flex; gap:1rem; margin-top:1rem;">
               <label style="display:flex; align-items:center; gap:0.5rem; font-size:0.8rem;"><input type="checkbox" id="set-req-sponsorship" ${reqSponsorship ? 'checked' : ''}> Require Future Visa Sponsorship</label>
               <label style="display:flex; align-items:center; gap:0.5rem; font-size:0.8rem;"><input type="checkbox" id="set-open-relocation" ${openRelocation ? 'checked' : ''}> Open to Relocation</label>
            </div>
          </div>

          <div style="background:var(--bg-input); border:1px solid var(--border-subtle); border-radius:4px; padding:1.25rem; margin-bottom:1rem;">
            <h4 style="font-weight:500; margin-bottom:1rem;">3. Job Expectations & Certifications</h4>
            <div style="display:flex; gap:1rem; flex-wrap:wrap;">
              <div style="flex:1;">
                <label style="display:block; font-size:0.75rem; color:var(--text-muted); margin-bottom:0.4rem;">Employment Type</label>
                <select id="set-emp-type" style="width:100%; background:var(--bg-card); color:var(--text-main); border:1px solid var(--border-subtle); border-radius:4px; padding:0.5rem;">
                  <option value="any" ${employmentType === 'any' ? 'selected' : ''}>Any</option>
                  <option value="full-time" ${employmentType === 'full-time' ? 'selected' : ''}>Full-Time</option>
                  <option value="internship" ${employmentType === 'internship' ? 'selected' : ''}>Internship / Co-op</option>
                  <option value="contract" ${employmentType === 'contract' ? 'selected' : ''}>Contract / Freelance</option>
                </select>
              </div>
              <div style="flex:1;">
                <label style="display:block; font-size:0.75rem; color:var(--text-muted); margin-bottom:0.4rem;">Company Size</label>
                <select id="set-company-size" style="width:100%; background:var(--bg-card); color:var(--text-main); border:1px solid var(--border-subtle); border-radius:4px; padding:0.5rem;">
                  <option value="any" ${companySize === 'any' ? 'selected' : ''}>Any</option>
                  <option value="startup" ${companySize === 'startup' ? 'selected' : ''}>Startup (1-50)</option>
                  <option value="mid" ${companySize === 'mid' ? 'selected' : ''}>Mid-size (51-1000)</option>
                  <option value="enterprise" ${companySize === 'enterprise' ? 'selected' : ''}>Enterprise (1000+)</option>
                </select>
              </div>
              <div style="flex:1;">
                <label style="display:block; font-size:0.75rem; color:var(--text-muted); margin-bottom:0.4rem;">Target Salary Min ($)</label>
                <input type="number" id="set-salary" placeholder="e.g. 80000" value="${targetSalary}" style="width:100%; background:var(--bg-card); color:var(--text-main); border:1px solid var(--border-subtle); border-radius:4px; padding:0.5rem;">
              </div>
            </div>
            <div style="margin-top:1rem;">
                <label style="display:block; font-size:0.75rem; color:var(--text-muted); margin-bottom:0.4rem;">Professional Certifications (Comma separated)</label>
                <input type="text" id="set-certifications" placeholder="e.g. CPA, AWS Certified, RN, CFA" value="${certifications}" style="width:100%; background:var(--bg-card); color:var(--text-main); border:1px solid var(--border-subtle); border-radius:4px; padding:0.5rem;">
            </div>
          </div>

          <div style="display:flex; justify-content:flex-end; gap:0.5rem; margin-top:1.5rem;">
            <button onclick="document.getElementById('settings-modal').remove()" class="btn">Cancel</button>
            <button onclick="saveProfileSettings()" class="btn btn-primary">Save Preferences</button>
          </div>
        </div>
      </div>`;
      document.body.insertAdjacentHTML('beforeend', html);
    }

    function saveProfileSettings() {
      const profile = JSON.parse(localStorage.getItem('USER_PROFILE_SESSION') || '{}');
      
      profile.authCountry = document.getElementById('set-auth-country').value;
      profile.batchYear = document.getElementById('set-batch').value;
      profile.authType = document.getElementById('set-auth-type').value;
      
      profile.educationLevel = document.getElementById('set-edu-level').value;
      profile.educationStatus = document.getElementById('set-edu-status').value;
      profile.clearanceStatus = document.getElementById('set-clearance').value;
      profile.reqSponsorship = document.getElementById('set-req-sponsorship').checked;
      profile.openRelocation = document.getElementById('set-open-relocation').checked;
      profile.targetSalary = document.getElementById('set-salary').value;
      profile.companySize = document.getElementById('set-company-size').value;
      profile.employmentType = document.getElementById('set-emp-type').value;
      profile.certifications = document.getElementById('set-certifications').value;
      
      localStorage.setItem('USER_PROFILE_SESSION', JSON.stringify(profile));
      
      document.getElementById('settings-modal').remove();
      fetchJobs(); // Refetch jobs to apply comprehensive logic
    }

    function openSupportPortal() {
      let html = `<div style="position:fixed; top:0; left:0; right:0; bottom:0; background:rgba(0,0,0,0.85); display:flex; align-items:center; justify-content:center; z-index:2000;" id="support-modal">
        <div style="background:var(--bg-card); border:1px solid var(--border-subtle); border-radius:6px; padding:2rem; max-width:500px; width:90%; color:var(--text-main);">
          <h2 style="font-weight:600; font-size:1.25rem; margin-bottom:0.2rem;">Support & Ticketing</h2>
          <p style="color:var(--text-muted); font-size:0.85rem; margin-bottom:1.5rem;">Submit a ticket to the admin team.</p>
          
          <label style="display:block; font-size:0.75rem; color:var(--text-muted); margin-bottom:0.4rem;">Ticket Category</label>
          <select id="ticket-cat" style="width:100%; background:var(--bg-input); color:var(--text-main); border:1px solid var(--border-subtle); border-radius:4px; padding:0.5rem; margin-bottom:1rem;">
            <option value="feedback">General Feedback / Bug Report</option>
            <option value="billing">Upgrade Tier / Billing Issue</option>
            <option value="appeal">Appeal Account Suspension</option>
            <option value="question">Admin Question</option>
          </select>
          
          <label style="display:block; font-size:0.75rem; color:var(--text-muted); margin-bottom:0.4rem;">Message</label>
          <textarea id="ticket-msg" rows="4" style="width:100%; background:var(--bg-input); color:var(--text-main); border:1px solid var(--border-subtle); border-radius:4px; padding:0.5rem; margin-bottom:1.5rem;" placeholder="Describe your issue..."></textarea>
          
          <div style="display:flex; justify-content:flex-end; gap:0.5rem;">
            <button onclick="document.getElementById('support-modal').remove()" class="btn">Cancel</button>
            <button onclick="submitTicket()" class="btn btn-primary">Submit Ticket</button>
          </div>
        </div>
      </div>`;
      document.body.insertAdjacentHTML('beforeend', html);
    }

    async function submitTicket() {
        const cat = document.getElementById('ticket-cat').value;
        const msg = document.getElementById('ticket-msg').value;
        
        const btn = document.querySelector('#support-modal .btn-primary');
        btn.innerText = "Submitting...";
        
        try {
            await fetch('/api/support/ticket', {
                method: 'POST',
                body: JSON.stringify({ category: cat, message: msg }),
                headers: { 'Content-Type': 'application/json' }
            });
            document.getElementById('support-modal').remove();
            alert("Ticket submitted successfully. The admin team will get back to you.");
        } catch(e) {
            alert("Error submitting ticket.");
            document.getElementById('support-modal').remove();
        }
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
      <h3 id="progress-header">⚡ Real-Time Global Scraper Crawl Progress</h3>
      <span class="badge" style="background:#2563eb; color:white;">RUNNING INGESTION</span>
    </div>
    <div style="background:#0f172a; border-radius:10px; height:24px; overflow:hidden; position:relative; border:1px solid #334155;">
      <div style="background:linear-gradient(90deg, #2563eb, #10b981); height:100%; width:0%; transition:width 0.5s;" id="progress-bar"></div>
      <div style="position:absolute; top:0; left:0; right:0; bottom:0; display:flex; align-items:center; justify-content:center; font-size:0.75rem; font-weight:700;" id="progress-text">Loading Progress...</div>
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
      // Load Stats for Progress Bar
      try {
        const statsRes = await fetch('/api/stats');
        const stats = await statsRes.json();
        if(stats && stats.total_targets) {
            const pct = Math.min(100, Math.round((stats.scraped_companies / stats.total_targets) * 100));
            document.getElementById('progress-bar').style.width = pct + '%';
            document.getElementById('progress-text').innerText = `${stats.scraped_companies} of ${stats.total_targets} Companies Scraped (${pct}%) • ${stats.total} Active Roles Ingested`;
            document.getElementById('progress-header').innerText = `⚡ Real-Time Global Scraper Crawl Progress (${stats.total_targets} Targets)`;
        }
      } catch (e) {
        console.error("Error loading stats:", e);
      }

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
