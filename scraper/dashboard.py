import os
import json
import logging
import urllib.parse
import time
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

_STATUS_CACHE = {"timestamp": 0, "data": {}}

def get_scraping_status() -> dict[str, str]:
    now = time.time()
    if now - _STATUS_CACHE["timestamp"] < 5 and _STATUS_CACHE["data"]:
        return _STATUS_CACHE["data"]

    status_dict = {}
    
    # 1. Try reading from scraper_state.json first
    state_path = SCRAPER_DIR / "scraper_state.json"
    import datetime
    today_str = datetime.date.today().strftime("%Y-%m-%d")
    
    if state_path.exists():
        try:
            state = json.loads(state_path.read_text(encoding="utf-8"))
            if state.get("date") == today_str:
                for tid in state.get("completed", []):
                    status_dict[tid.lower()] = "Completed"
        except Exception as e:
            log.error(f"Error reading scraper_state.json: {e}")

    # 2. Fallback/augment with scraper.log or scraper_cron.log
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
                    f.readline()  # skip partial line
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
        # Override to suppress default HTTP logs to keep console clean
        pass

    def send_json(self, data, status=200):
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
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
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()

    def do_GET(self):
        parsed_path = urllib.parse.urlparse(self.path)
        path = parsed_path.path
        query = urllib.parse.parse_qs(parsed_path.query)

        # 1. HTML Dashboard Page
        if path == "/":
            self.send_html(HTML_CONTENT)
            return

        # 2. API: Get Jobs
        elif path == "/api/jobs":
            status_filter = query.get("status", ["unreviewed"])[0]
            track_filter = query.get("track", [""])[0]
            search_query = query.get("search", [""])[0].lower()
            role_type_filter = query.get("role_type", ["internship"])[0]

            try:
                conn = psycopg2.connect(DB_DSN)
                with conn.cursor() as cur:
                    # Determine WHERE conditions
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
                        """
                    )
                    
                    rows = cur.fetchall()
                    jobs = []
                    for row in rows:
                        job_id, target_id, company, title, url, location, ats_job_id, posted_at, scraped_at, reviewed, applied, role_type = row
                        
                        # Apply track filter if specified (in-memory filtering)
                        tracks = get_job_tracks(target_id)
                        if track_filter and track_filter.lower() not in [t.lower() for t in tracks]:
                            continue
                            
                        jobs.append({
                            "id": job_id,
                            "target_id": target_id,
                            "company": company,
                            "title": title,
                            "url": url,
                            "location": location or "unknown",
                            "job_id": ats_job_id or "",
                            "posted_at": posted_at or "",
                            "scraped_at": scraped_at.isoformat(),
                            "reviewed": reviewed,
                            "applied": applied,
                            "role_type": role_type,
                            "tracks": tracks
                        })
                    
                    self.send_json({"jobs": jobs})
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

                    cur.execute(
                        f"""
                        SELECT 
                            COUNT(*) as total,
                            SUM(CASE WHEN NOT reviewed AND NOT applied THEN 1 ELSE 0 END) as pending,
                            SUM(CASE WHEN reviewed AND NOT applied THEN 1 ELSE 0 END) as reviewed,
                            SUM(CASE WHEN applied THEN 1 ELSE 0 END) as applied
                        FROM jobs
                        WHERE {condition}
                        """
                    )
                    row = cur.fetchone()
                    stats = {
                        "total": row[0] or 0,
                        "pending": row[1] or 0,
                        "reviewed": row[2] or 0,
                        "applied": row[3] or 0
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
                        # Skip OSS/GitHub contribution targets
                        if t.get("scrape_method") == "github_api" or "OSS contribution" in t.get("name", ""):
                            continue
                        name = t.get("name", "")
                        tid = t.get("id", "")
                        
                        # Match status by name or ID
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

        # 5. API: Outreach startups
        elif path == "/api/outreach":
            startups = [
                {
                    "company": "Sarvam AI",
                    "region": "India",
                    "round": "Series B",
                    "amount": "$234M",
                    "industry": "Artificial Intelligence / LLM Infrastructure",
                    "contact_name": "Vivek Raghavan",
                    "contact_role": "Co-founder & Tech Lead",
                    "contact_email": "vivek@sarvam.ai",
                    "date": "H1 2026"
                },
                {
                    "company": "Fractile",
                    "region": "Europe (London, UK)",
                    "round": "Series A",
                    "amount": "$15M+",
                    "industry": "AI Hardware / Semiconductors",
                    "contact_name": "Walter Goodwin",
                    "contact_role": "Founder & CEO / Tech Lead",
                    "contact_email": "walter@fractile.ai",
                    "date": "H1 2026"
                },
                {
                    "company": "4baseCare",
                    "region": "India (Bangalore)",
                    "round": "Series B",
                    "amount": "Undisclosed",
                    "industry": "Oncology Genomics / Digital Health",
                    "contact_name": "Dr. Amit Dutt",
                    "contact_role": "CTO",
                    "contact_email": "amit@4basecare.com",
                    "date": "July 2026"
                },
                {
                    "company": "QuantWare",
                    "region": "Europe (Delft, Netherlands)",
                    "round": "Series A",
                    "amount": "$7.5M+",
                    "industry": "Quantum Computing Processors",
                    "contact_name": "Matthijs Rijlaarsdam",
                    "contact_role": "CTO & Co-founder",
                    "contact_email": "matthijs@quantware.com",
                    "date": "H1 2026"
                },
                {
                    "company": "Kraken Technology",
                    "region": "Europe (UK)",
                    "round": "Series B",
                    "amount": "$175M",
                    "industry": "Autonomous Maritime Vessels / Robotics",
                    "contact_name": "Engineering Lead",
                    "contact_role": "CTO Office",
                    "contact_email": "engineering@krakentechnology.com",
                    "date": "2026"
                },
                {
                    "company": "BiofuelCircle",
                    "region": "India (Pune)",
                    "round": "Series B",
                    "amount": "$3.67M",
                    "industry": "Bioenergy Digital Marketplace",
                    "contact_name": "Ashwin Sokke",
                    "contact_role": "Co-founder & Tech Lead",
                    "contact_email": "ashwin.sokke@biofuelcircle.com",
                    "date": "July 2026"
                },
                {
                    "company": "E3 Technologies",
                    "region": "India",
                    "round": "Series A",
                    "amount": "$7.8M",
                    "industry": "R&D / Advanced Engineering",
                    "contact_name": "CTO Office",
                    "contact_role": "Engineering Leadership",
                    "contact_email": "cto@e3tech.in",
                    "date": "July 2026"
                },
                {
                    "company": "Isomorphic Labs",
                    "region": "Europe (London, UK)",
                    "round": "Series B",
                    "amount": "Undisclosed (Alphabet backed)",
                    "industry": "AI Drug Discovery / DeepMind spinout",
                    "contact_name": "Sergei Yakneen",
                    "contact_role": "CTO",
                    "contact_email": "cto@isomorphiclabs.com",
                    "date": "H1 2026"
                },
                {
                    "company": "Focused Energy",
                    "region": "Europe (Germany)",
                    "round": "Series A",
                    "amount": "$15M+",
                    "industry": "Fusion Energy / Laser Tech",
                    "contact_name": "Markus Roth",
                    "contact_role": "Co-founder & CTO",
                    "contact_email": "markus.roth@focused-energy.de",
                    "date": "2026"
                },
                {
                    "company": "Helsing",
                    "region": "Europe (Munich, Germany)",
                    "round": "Series B/C",
                    "amount": "$220M+",
                    "industry": "Defense AI / Deep Tech Software",
                    "contact_name": "Engineering Lead",
                    "contact_role": "CTO Office",
                    "contact_email": "outreach@helsing.ai",
                    "date": "H1 2026"
                },
                {
                    "company": "Sumosave",
                    "region": "India",
                    "round": "Series A",
                    "amount": "$5.23M",
                    "industry": "Fintech / Wealth Management",
                    "contact_name": "CTO Office",
                    "contact_role": "Tech Lead",
                    "contact_email": "cto@sumosave.in",
                    "date": "July 2026"
                },
                {
                    "company": "Wheelocity",
                    "region": "India (Chennai)",
                    "round": "Series A",
                    "amount": "$8.5M",
                    "industry": "Agri-fintech Supply Chain Logistics",
                    "contact_name": "Selvam VMS",
                    "contact_role": "Founder & Tech Lead",
                    "contact_email": "selvam@wheelocity.co",
                    "date": "July 2026"
                },
                {
                    "company": "Deccan AI",
                    "region": "India",
                    "round": "Series A",
                    "amount": "$25M",
                    "industry": "AI Post-Training & Reinforcement Learning",
                    "contact_name": "Engineering Lead",
                    "contact_role": "CTO Office",
                    "contact_email": "cto@deccan.ai",
                    "date": "March 2026"
                }
            ]
            self.send_json({"startups": startups})
            return

        self.send_response(404)
        self.end_headers()

    def do_POST(self):
        parsed_path = urllib.parse.urlparse(self.path)
        path = parsed_path.path
        
        # Match routes like /api/jobs/<id>/review or /api/jobs/<id>/applied
        review_match = re.match(r"^/api/jobs/(\d+)/review$", path)
        applied_match = re.match(r"^/api/jobs/(\d+)/applied$", path)

        if review_match:
            job_id = int(review_match.group(1))
            try:
                conn = psycopg2.connect(DB_DSN)
                with conn.cursor() as cur:
                    cur.execute("UPDATE jobs SET reviewed = TRUE WHERE id = %s RETURNING id", (job_id,))
                    updated = cur.fetchone()
                    if updated:
                        self.send_json({"success": True, "id": job_id})
                    else:
                        self.send_json({"error": "Job not found"}, 404)
                conn.commit()
                conn.close()
            except Exception as e:
                log.error(f"Database error in POST review: {e}")
                self.send_json({"error": str(e)}, 500)
            return

        elif applied_match:
            job_id = int(applied_match.group(1))
            try:
                conn = psycopg2.connect(DB_DSN)
                with conn.cursor() as cur:
                    cur.execute("UPDATE jobs SET applied = TRUE, reviewed = TRUE WHERE id = %s RETURNING id", (job_id,))
                    updated = cur.fetchone()
                    if updated:
                        self.send_json({"success": True, "id": job_id})
                    else:
                        self.send_json({"error": "Job not found"}, 404)
                conn.commit()
                conn.close()
            except Exception as e:
                log.error(f"Database error in POST applied: {e}")
                self.send_json({"error": str(e)}, 500)
            return

        self.send_response(404)
        self.end_headers()

# Embedded Single-Page App HTML/CSS/JS (Dark Glassmorphic UI)
import re

HTML_CONTENT = """<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Career Scraper Dashboard</title>
    <link href="https://fonts.googleapis.com/css2?family=Plus+Jakarta+Sans:wght@300;400;500;600;700&display=swap" rel="stylesheet">
    <style>
        :root {
            --bg-color: #080c14;
            --sidebar-bg: rgba(13, 20, 35, 0.45);
            --card-bg: rgba(17, 28, 52, 0.55);
            --border-color: rgba(255, 255, 255, 0.08);
            --border-hover: rgba(255, 255, 255, 0.16);
            --text-primary: #f3f4f6;
            --text-secondary: #9ca3af;
            --accent-glow: rgba(59, 130, 246, 0.35);
            
            --color-primary: #3b82f6;
            --color-success: #10b981;
            --color-warning: #f59e0b;
            --color-danger: #ef4444;
        }

        * {
            box-sizing: border-box;
            margin: 0;
            padding: 0;
        }

        body {
            font-family: 'Plus Jakarta Sans', sans-serif;
            background-color: var(--bg-color);
            color: var(--text-primary);
            min-height: 100vh;
            display: flex;
            overflow-x: hidden;
            background-image: 
                radial-gradient(circle at 10% 20%, rgba(59, 130, 246, 0.08) 0%, transparent 40%),
                radial-gradient(circle at 90% 80%, rgba(16, 185, 129, 0.06) 0%, transparent 40%);
        }

        /* Custom Scrollbar */
        ::-webkit-scrollbar {
            width: 8px;
            height: 8px;
        }
        ::-webkit-scrollbar-track {
            background: rgba(8, 12, 20, 0.5);
        }
        ::-webkit-scrollbar-thumb {
            background: rgba(255, 255, 255, 0.1);
            border-radius: 4px;
        }
        ::-webkit-scrollbar-thumb:hover {
            background: rgba(255, 255, 255, 0.2);
        }

        /* Sidebar Layout */
        aside {
            width: 320px;
            background: var(--sidebar-bg);
            backdrop-filter: blur(20px);
            -webkit-backdrop-filter: blur(20px);
            border-right: 1px solid var(--border-color);
            padding: 2.5rem 1.75rem;
            display: flex;
            flex-direction: column;
            gap: 2.5rem;
            position: fixed;
            height: 100vh;
            z-index: 10;
            overflow-y: auto;
        }

        .logo-container {
            display: flex;
            align-items: center;
            gap: 0.75rem;
        }

        .logo-icon {
            width: 32px;
            height: 32px;
            background: linear-gradient(135deg, var(--color-primary), var(--color-success));
            border-radius: 8px;
            display: flex;
            align-items: center;
            justify-content: center;
            font-weight: 700;
            color: #fff;
            box-shadow: 0 0 16px var(--accent-glow);
        }

        .logo-title {
            font-size: 1.25rem;
            font-weight: 700;
            letter-spacing: -0.5px;
            background: linear-gradient(to right, #ffffff, #9ca3af);
            -webkit-background-clip: text;
            -webkit-text-fill-color: transparent;
        }

        /* Navigation Stats */
        .nav-stats {
            display: flex;
            flex-direction: column;
            gap: 0.75rem;
        }

        .stat-card {
            background: rgba(255, 255, 255, 0.02);
            border: 1px solid var(--border-color);
            border-radius: 12px;
            padding: 1rem 1.25rem;
            display: flex;
            justify-content: space-between;
            align-items: center;
            cursor: pointer;
            transition: all 0.3s cubic-bezier(0.4, 0, 0.2, 1);
        }

        .stat-card:hover {
            background: rgba(255, 255, 255, 0.04);
            border-color: var(--border-hover);
            transform: translateY(-2px);
        }

        .stat-card.active {
            background: rgba(59, 130, 246, 0.1);
            border-color: var(--color-primary);
            box-shadow: 0 0 15px rgba(59, 130, 246, 0.15);
        }

        .stat-label {
            font-size: 0.875rem;
            font-weight: 500;
            color: var(--text-secondary);
        }

        .stat-value {
            font-size: 1.25rem;
            font-weight: 700;
        }

        .stat-card.active .stat-label {
            color: #fff;
        }

        /* Filter Section */
        .filters-section {
            display: flex;
            flex-direction: column;
            gap: 1.25rem;
        }

        .filter-title {
            font-size: 0.75rem;
            text-transform: uppercase;
            letter-spacing: 1px;
            color: var(--text-secondary);
            font-weight: 600;
        }

        .search-box {
            position: relative;
        }

        .search-input {
            width: 100%;
            background: rgba(0, 0, 0, 0.2);
            border: 1px solid var(--border-color);
            border-radius: 10px;
            padding: 0.75rem 1rem;
            color: #fff;
            font-family: inherit;
            font-size: 0.875rem;
            outline: none;
            transition: all 0.3s;
        }

        .search-input:focus {
            border-color: var(--color-primary);
            box-shadow: 0 0 10px rgba(59, 130, 246, 0.15);
        }

        .track-list {
            display: flex;
            flex-direction: column;
            gap: 0.5rem;
        }

        .track-item {
            display: flex;
            align-items: center;
            gap: 0.75rem;
            padding: 0.6rem 0.85rem;
            border-radius: 8px;
            cursor: pointer;
            font-size: 0.875rem;
            font-weight: 500;
            color: var(--text-secondary);
            transition: all 0.2s;
        }

        .track-item:hover, .track-item.active {
            color: #fff;
            background: rgba(255, 255, 255, 0.03);
        }

        .track-item.active {
            font-weight: 600;
            color: var(--color-primary);
        }

        .track-dot {
            width: 8px;
            height: 8px;
            border-radius: 50%;
            background: var(--text-secondary);
        }

        .track-item.active .track-dot {
            background: var(--color-primary);
            box-shadow: 0 0 8px var(--color-primary);
        }

        /* Role Filter */
        .role-list {
            display: flex;
            flex-direction: column;
            gap: 0.5rem;
        }

        .role-item {
            display: flex;
            align-items: center;
            gap: 0.75rem;
            padding: 0.6rem 0.85rem;
            border-radius: 8px;
            cursor: pointer;
            font-size: 0.875rem;
            font-weight: 500;
            color: var(--text-secondary);
            transition: all 0.2s;
        }

        .role-item:hover, .role-item.active {
            color: #fff;
            background: rgba(255, 255, 255, 0.03);
        }

        .role-item.active {
            font-weight: 600;
            color: var(--color-primary);
        }

        .role-dot {
            width: 8px;
            height: 8px;
            border-radius: 50%;
            background: var(--text-secondary);
        }

        .role-item.active .role-dot {
            background: var(--color-primary);
            box-shadow: 0 0 8px var(--color-primary);
        }

        /* Main Workspace Content */
        main {
            margin-left: 320px;
            flex: 1;
            padding: 3rem 4rem;
            max-width: 1400px;
        }

        header {
            display: flex;
            justify-content: space-between;
            align-items: center;
            margin-bottom: 2.5rem;
        }

        h1 {
            font-size: 1.75rem;
            font-weight: 700;
            letter-spacing: -0.5px;
        }

        .refresh-btn {
            background: rgba(255, 255, 255, 0.03);
            border: 1px solid var(--border-color);
            border-radius: 10px;
            padding: 0.75rem 1.25rem;
            color: #fff;
            font-family: inherit;
            font-weight: 600;
            font-size: 0.875rem;
            cursor: pointer;
            transition: all 0.3s;
            display: flex;
            align-items: center;
            gap: 0.5rem;
        }

        .refresh-btn:hover {
            background: rgba(255, 255, 255, 0.06);
            border-color: var(--border-hover);
            transform: translateY(-1px);
        }

        /* Jobs Grid/Cards */
        .jobs-grid {
            display: grid;
            grid-template-columns: 1fr;
            gap: 1.25rem;
        }

        .job-card {
            background: var(--card-bg);
            border: 1px solid var(--border-color);
            border-radius: 16px;
            padding: 1.75rem;
            display: flex;
            justify-content: space-between;
            align-items: center;
            gap: 2rem;
            transition: all 0.4s cubic-bezier(0.4, 0, 0.2, 1);
            backdrop-filter: blur(16px);
            -webkit-backdrop-filter: blur(16px);
            position: relative;
            overflow: hidden;
        }

        .job-card:hover {
            border-color: var(--border-hover);
            transform: translateY(-2px) scale(1.005);
            box-shadow: 0 10px 30px rgba(0, 0, 0, 0.2);
        }

        .job-details {
            display: flex;
            flex-direction: column;
            gap: 0.5rem;
            flex: 1;
        }

        .job-company {
            font-size: 0.875rem;
            font-weight: 600;
            color: var(--color-primary);
            text-transform: uppercase;
            letter-spacing: 0.5px;
        }

        .job-title {
            font-size: 1.25rem;
            font-weight: 700;
            letter-spacing: -0.2px;
            color: #fff;
        }

        .job-meta-row {
            display: flex;
            gap: 1.5rem;
            align-items: center;
            font-size: 0.875rem;
            color: var(--text-secondary);
            margin-top: 0.25rem;
        }

        .job-meta-item {
            display: flex;
            align-items: center;
            gap: 0.35rem;
        }

        .job-tracks {
            display: flex;
            gap: 0.5rem;
            margin-top: 0.5rem;
        }

        .track-badge {
            font-size: 0.75rem;
            font-weight: 600;
            padding: 0.25rem 0.6rem;
            border-radius: 6px;
            background: rgba(255, 255, 255, 0.04);
            border: 1px solid var(--border-color);
        }

        .track-badge.ai { color: #8b5cf6; border-color: rgba(139, 92, 246, 0.2); background: rgba(139, 92, 246, 0.05); }
        .track-badge.software { color: #3b82f6; border-color: rgba(59, 130, 246, 0.2); background: rgba(59, 130, 246, 0.05); }
        .track-badge.systems { color: #10b981; border-color: rgba(16, 185, 129, 0.2); background: rgba(16, 185, 129, 0.05); }
        .track-badge.embedded { color: #f59e0b; border-color: rgba(245, 158, 11, 0.2); background: rgba(245, 158, 11, 0.05); }
        .track-badge.hardware { color: #ec4899; border-color: rgba(236, 72, 153, 0.2); background: rgba(236, 72, 153, 0.05); }

        /* Status Badges */
        .status-badge {
            font-size: 0.75rem;
            font-weight: 600;
            padding: 0.25rem 0.6rem;
            border-radius: 6px;
            border: 1px solid var(--border-color);
        }
        .status-badge.completed { color: var(--color-success); border-color: rgba(16, 185, 129, 0.2); background: rgba(16, 185, 129, 0.05); box-shadow: 0 0 10px rgba(16, 185, 129, 0.1); }
        .status-badge.failed { color: var(--color-danger); border-color: rgba(239, 68, 68, 0.2); background: rgba(239, 68, 68, 0.05); box-shadow: 0 0 10px rgba(239, 68, 68, 0.1); }
        .status-badge.pending { color: var(--text-secondary); border-color: var(--border-color); background: rgba(255, 255, 255, 0.02); }

        /* Card Actions */
        .job-actions {
            display: flex;
            gap: 0.75rem;
            align-items: center;
        }

        .btn {
            padding: 0.65rem 1rem;
            border-radius: 8px;
            font-family: inherit;
            font-weight: 600;
            font-size: 0.8125rem;
            cursor: pointer;
            transition: all 0.2s;
            outline: none;
            display: flex;
            align-items: center;
            gap: 0.4rem;
        }

        .btn-primary {
            background: var(--color-primary);
            border: 1px solid transparent;
            color: #fff;
            box-shadow: 0 0 10px rgba(59, 130, 246, 0.2);
            text-decoration: none;
        }

        .btn-primary:hover {
            background: #2563eb;
            box-shadow: 0 0 15px rgba(59, 130, 246, 0.35);
        }

        .btn-secondary {
            background: rgba(255, 255, 255, 0.03);
            border: 1px solid var(--border-color);
            color: var(--text-secondary);
        }

        .btn-secondary:hover {
            background: rgba(255, 255, 255, 0.06);
            border-color: var(--border-hover);
            color: #fff;
        }

        .btn-success {
            background: rgba(16, 185, 129, 0.1);
            border: 1px solid rgba(16, 185, 129, 0.2);
            color: var(--color-success);
        }

        .btn-success:hover {
            background: var(--color-success);
            color: #fff;
        }

        /* Empty State */
        .empty-state {
            padding: 5rem 2rem;
            text-align: center;
            background: var(--card-bg);
            border: 1px dashed var(--border-color);
            border-radius: 20px;
            color: var(--text-secondary);
            display: flex;
            flex-direction: column;
            align-items: center;
            gap: 1rem;
        }

        .empty-icon {
            font-size: 2.5rem;
            opacity: 0.5;
        }

        /* Card animation when fading out */
        .fade-out {
            opacity: 0;
            transform: translateX(50px);
            height: 0;
            padding: 0;
            margin: 0;
            border: 0;
            overflow: hidden;
            pointer-events: none;
        }
    </style>
</head>
<body>
    <!-- Sidebar Navigation -->
    <aside>
        <div class="logo-container">
            <div class="logo-icon">J</div>
            <div class="logo-title">Internship Monitor</div>
        </div>

        <div class="nav-stats">
            <div class="stat-card active" id="tab-unreviewed" onclick="switchTab('unreviewed')">
                <span class="stat-label">Unreviewed</span>
                <span class="stat-value" id="count-unreviewed">-</span>
            </div>
            <div class="stat-card" id="tab-reviewed" onclick="switchTab('reviewed')">
                <span class="stat-label">Reviewed</span>
                <span class="stat-value" id="count-reviewed">-</span>
            </div>
            <div class="stat-card" id="tab-applied" onclick="switchTab('applied')">
                <span class="stat-label">Applied</span>
                <span class="stat-value" id="count-applied">-</span>
            </div>
            <div class="stat-card" id="tab-outreach" onclick="switchTab('outreach')">
                <span class="stat-label" style="display:flex;align-items:center;gap:0.25rem">Series A/B Outreach <span style="font-size:0.75rem;color:var(--color-warning)">🔥</span></span>
                <span class="stat-value" style="color:var(--color-warning)">Go</span>
            </div>
            <div class="stat-card" id="tab-status" onclick="switchTab('status')">
                <span class="stat-label">Scraper Status</span>
                <span class="stat-value" id="count-status">-</span>
            </div>
        </div>

        <div class="filters-section">
            <div class="filter-title">Role Type</div>
            <div class="role-list">
                <div class="role-item active" id="role-internship" onclick="switchRoleType('internship')">
                    <div class="role-dot" style="background:#3b82f6"></div>
                    Internships
                </div>
                <div class="role-item" id="role-new_grad" onclick="switchRoleType('new_grad')">
                    <div class="role-dot" style="background:#10b981"></div>
                    New Grad
                </div>
                <div class="role-item" id="role-founding_engineer" onclick="switchRoleType('founding_engineer')">
                    <div class="role-dot" style="background:#8b5cf6"></div>
                    Founding Engineer
                </div>
            </div>
        </div>

        <div class="filters-section">
            <div class="filter-title">Search</div>
            <div class="search-box">
                <input type="text" class="search-input" id="search-input" placeholder="Search title or company..." oninput="handleSearch()">
            </div>
        </div>

        <div class="filters-section">
            <div class="filter-title">Filter by Track</div>
            <div class="track-list">
                <div class="track-item active" id="track-all" onclick="filterTrack('')">
                    <div class="track-dot"></div>
                    All Tracks
                </div>
                <div class="track-item" id="track-systems" onclick="filterTrack('systems')">
                    <div class="track-dot" style="background:#10b981"></div>
                    Systems
                </div>
                <div class="track-item" id="track-software" onclick="filterTrack('software')">
                    <div class="track-dot" style="background:#3b82f6"></div>
                    Software
                </div>
                <div class="track-item" id="track-ai" onclick="filterTrack('ai')">
                    <div class="track-dot" style="background:#8b5cf6"></div>
                    AI / ML
                </div>
                <div class="track-item" id="track-hardware" onclick="filterTrack('hardware')">
                    <div class="track-dot" style="background:#ec4899"></div>
                    Hardware
                </div>
                <div class="track-item" id="track-embedded" onclick="filterTrack('embedded')">
                    <div class="track-dot" style="background:#f59e0b"></div>
                    Embedded
                </div>
            </div>
        </div>
    </aside>

    <!-- Main Content Workspace -->
    <main>
        <header>
            <div>
                <h1 id="dashboard-heading">Unreviewed Postings</h1>
            </div>
            <button class="refresh-btn" onclick="loadDashboard()">
                Refresh Data
            </button>
        </header>

        <section class="jobs-grid" id="jobs-container">
            <!-- Loading indicator -->
            <div style="text-align: center; padding: 4rem; color: var(--text-secondary);">Loading job postings...</div>
        </section>
    </main>

    <script>
        let currentTab = 'unreviewed';
        let currentTrack = '';
        let currentSearch = '';
        let currentRoleType = 'internship';

        function switchRoleType(roleType) {
            currentRoleType = roleType;
            
            // UI role selection update
            document.querySelectorAll('.role-item').forEach(i => i.classList.remove('active'));
            document.getElementById(`role-${roleType}`).classList.add('active');

            loadStats();
            if (currentTab === 'status') {
                loadCompanies();
            } else {
                loadJobs();
            }
        }

        function switchTab(tab) {
            currentTab = tab;
            
            // UI tab class update
            document.querySelectorAll('.stat-card').forEach(c => c.classList.remove('active'));
            document.getElementById(`tab-${tab}`).classList.add('active');

            // Header title update
            const headings = {
                'unreviewed': 'Unreviewed Postings',
                'reviewed': 'Reviewed Postings',
                'applied': 'Applied Postings',
                'status': 'Scraper Execution Status',
                'outreach': 'Series A & B Startups - Direct Outreach'
            };
            document.getElementById('dashboard-heading').innerText = headings[tab];

            if (tab === 'status') {
                loadCompanies();
            } else if (tab === 'outreach') {
                loadOutreachStartups();
            } else {
                loadJobs();
            }
        }

        function filterTrack(track) {
            currentTrack = track;
            
            // UI track selection update
            document.querySelectorAll('.track-item').forEach(i => i.classList.remove('active'));
            if (track) {
                document.getElementById(`track-${track}`).classList.add('active');
            } else {
                document.getElementById('track-all').classList.add('active');
            }

            if (currentTab === 'status') {
                loadCompanies();
            } else {
                loadJobs();
            }
        }

        let searchTimeout;
        function handleSearch() {
            clearTimeout(searchTimeout);
            searchTimeout = setTimeout(() => {
                currentSearch = document.getElementById('search-input').value;
                if (currentTab === 'status') {
                    loadCompanies();
                } else {
                    loadJobs();
                }
            }, 300);
        }

        async function loadStats() {
            try {
                const response = await fetch(`/api/stats?role_type=${currentRoleType}`);
                const stats = await response.json();
                
                document.getElementById('count-unreviewed').innerText = stats.pending;
                document.getElementById('count-reviewed').innerText = stats.reviewed;
                document.getElementById('count-applied').innerText = stats.applied;

                // Load companies count for scraper status
                const compResp = await fetch('/api/companies');
                const compData = await compResp.json();
                const totalComp = compData.companies.length;
                const completedComp = compData.companies.filter(c => c.status !== 'Pending').length;
                document.getElementById('count-status').innerText = `${completedComp}/${totalComp}`;
            } catch (err) {
                console.error("Error loading stats:", err);
            }
        }

        async function loadJobs() {
            const container = document.getElementById('jobs-container');
            container.innerHTML = '<div style="text-align: center; padding: 4rem; color: var(--text-secondary);">Loading jobs...</div>';

            try {
                const params = new URLSearchParams({
                    status: currentTab,
                    track: currentTrack,
                    search: currentSearch,
                    role_type: currentRoleType
                });
                
                const response = await fetch(`/api/jobs?${params.toString()}`);
                const data = await response.json();
                const jobs = data.jobs;

                if (!jobs || jobs.length === 0) {
                    container.innerHTML = `
                        <div class="empty-state">
                            <div class="empty-icon">📁</div>
                            <h3>No postings found</h3>
                            <p>Try modifying your search query or filters.</p>
                        </div>
                    `;
                    return;
                }

                container.innerHTML = '';
                jobs.forEach(job => {
                    const card = document.createElement('div');
                    card.className = 'job-card';
                    card.id = `job-${job.id}`;

                    // Formats date
                    const date = new Date(job.scraped_at);
                    const formattedDate = date.toLocaleDateString(undefined, {month: 'short', day: 'numeric'});

                    // Tracks HTML
                    const tracksHtml = job.tracks.map(t => `<span class="track-badge ${t.toLowerCase()}">${t}</span>`).join(' ');

                    // Dynamic actions block based on current tab
                    let actionsHtml = '';
                    if (currentTab === 'unreviewed') {
                        actionsHtml = `
                            <button class="btn btn-secondary" onclick="markReviewed(${job.id})">Dismiss</button>
                            <button class="btn btn-success" onclick="markApplied(${job.id})">Applied</button>
                            <a href="${job.url}" target="_blank" class="btn btn-primary">Apply</a>
                        `;
                    } else if (currentTab === 'reviewed') {
                        actionsHtml = `
                            <button class="btn btn-success" onclick="markApplied(${job.id})">Applied</button>
                            <a href="${job.url}" target="_blank" class="btn btn-primary">Apply</a>
                        `;
                    } else if (currentTab === 'applied') {
                        actionsHtml = `
                            <a href="${job.url}" target="_blank" class="btn btn-primary">Link</a>
                        `;
                    }

                    card.innerHTML = `
                        <div class="job-details">
                            <span class="job-company">${job.company}</span>
                            <span class="job-title">${job.title}</span>
                            <div class="job-meta-row">
                                <div class="job-meta-item">📍 ${job.location}</div>
                                <div class="job-meta-item">📅 Scraped ${formattedDate}</div>
                            </div>
                            <div class="job-tracks">${tracksHtml}</div>
                        </div>
                        <div class="job-actions">
                            ${actionsHtml}
                        </div>
                    `;
                    container.appendChild(card);
                });
            } catch (err) {
                console.error("Error loading jobs:", err);
                container.innerHTML = `<div style="text-align: center; padding: 4rem; color: var(--color-danger);">Failed to load jobs: ${err.message}</div>`;
            }
        }

        async function loadCompanies() {
            const container = document.getElementById('jobs-container');
            container.innerHTML = '<div style="text-align: center; padding: 4rem; color: var(--text-secondary);">Loading companies...</div>';

            try {
                const response = await fetch('/api/companies');
                const data = await response.json();
                const companies = data.companies;

                // In-memory filters
                let filtered = companies;
                if (currentTrack) {
                    filtered = filtered.filter(c => c.tracks.map(t => t.toLowerCase()).includes(currentTrack.toLowerCase()));
                }
                if (currentSearch) {
                    const s = currentSearch.toLowerCase();
                    filtered = filtered.filter(c => c.name.toLowerCase().includes(s) || c.id.toLowerCase().includes(s));
                }

                if (!filtered || filtered.length === 0) {
                    container.innerHTML = `
                        <div class="empty-state">
                            <div class="empty-icon">🏢</div>
                            <h3>No companies found</h3>
                            <p>Try modifying your search query or track filters.</p>
                        </div>
                    `;
                    return;
                }

                container.innerHTML = '';
                filtered.forEach(company => {
                    const card = document.createElement('div');
                    card.className = 'job-card';
                    
                    const tracksHtml = company.tracks.map(t => `<span class="track-badge ${t.toLowerCase()}">${t}</span>`).join(' ');
                    const statusClass = company.status.toLowerCase();
                    const statusHtml = `<span class="status-badge ${statusClass}">${company.status}</span>`;

                    card.innerHTML = `
                        <div class="job-details">
                            <span class="job-company">${company.name}</span>
                            <span class="job-title" style="font-size:0.875rem; color:var(--text-secondary); margin-top:0.25rem;">Target ID: ${company.id}</span>
                            <div class="job-meta-row" style="margin-top:0.5rem;">
                                <div class="job-meta-item">Engine: ${company.ats}</div>
                            </div>
                            <div class="job-tracks" style="margin-top:0.75rem;">${tracksHtml}</div>
                        </div>
                        <div class="job-actions">
                            ${statusHtml}
                        </div>
                    `;
                    container.appendChild(card);
                });
            } catch (err) {
                console.error("Error loading companies:", err);
                container.innerHTML = `<div style="text-align: center; padding: 4rem; color: var(--color-danger);">Failed to load companies: ${err.message}</div>`;
            }
        }

        async function loadOutreachStartups() {
            const container = document.getElementById('jobs-container');
            container.innerHTML = '<div style="text-align: center; padding: 4rem; color: var(--text-secondary);">Loading Series A & B startups...</div>';

            try {
                const response = await fetch('/api/outreach');
                const data = await response.json();
                const startups = data.startups;

                if (!startups || startups.length === 0) {
                    container.innerHTML = '<div style="text-align: center; padding: 4rem; color: var(--text-secondary);">No startups found.</div>';
                    return;
                }

                container.innerHTML = '';
                startups.forEach((startup, index) => {
                    const card = document.createElement('div');
                    card.className = 'job-card';
                    card.style.borderLeft = '4px solid var(--color-warning)';
                    
                    const templateText = `Subject: Founding Engineer / Early SWE Opportunity - MIT Manipal Graduate (May 2027)

Hi ${startup.contact_name},

I saw that ${startup.company} recently raised its ${startup.round} and is scaling the engineering team. I am a B.Tech Computer Science student graduating from MIT Manipal in May 2027 with strong experience in software systems and engineering. 

I would love to learn more about the early technical challenges you are tackling and see if there is an opportunity to contribute to your engineering team.

Are you open to a brief chat sometime?

Best regards,
[Your Name]
Portfolio/GitHub: [Your Link]`;

                    const escapedTemplate = encodeURIComponent(templateText);

                    card.innerHTML = `
                        <div class="job-details">
                            <div style="display:flex; align-items:center; gap:0.75rem;">
                                <span class="job-company">${startup.company}</span>
                                <span class="track-badge software" style="background:rgba(245, 158, 11, 0.15); color:var(--color-warning)">${startup.round}</span>
                                <span class="track-badge systems">${startup.amount}</span>
                            </div>
                            <span class="job-title" style="font-size:0.95rem; font-weight:600; color:var(--text-secondary); margin-top:0.25rem;">${startup.industry}</span>
                            <div class="job-meta-row" style="margin-top:0.75rem; gap:1.5rem;">
                                <div class="job-meta-item">📍 ${startup.region}</div>
                                <div class="job-meta-item">📅 Funded: ${startup.date}</div>
                            </div>
                            <div style="background:rgba(255,255,255,0.02); border:1px solid var(--border-color); border-radius:8px; padding:0.75rem 1rem; margin-top:1rem;">
                                <div style="font-size:0.75rem; text-transform:uppercase; color:var(--text-secondary); font-weight:600; margin-bottom:0.25rem;">Outreach Target:</div>
                                <div style="font-weight:600; font-size:0.875rem; color:#fff;">${startup.contact_name} (${startup.contact_role})</div>
                                <div style="font-size:0.875rem; color:var(--color-primary); margin-top:0.15rem; font-family:monospace;">${startup.contact_email}</div>
                            </div>
                        </div>
                        <div class="job-actions" style="display:flex; flex-direction:column; gap:0.5rem;">
                            <a href="mailto:${startup.contact_email}?subject=Founding%20Engineer%20Opportunity&body=Hi%20${startup.contact_name}%2C" class="btn btn-primary" style="width:100%; text-align:center;">Email CTO</a>
                            <button class="btn btn-secondary" onclick="copyTemplate('${escapedTemplate}')" style="width:100%;">Copy Template</button>
                        </div>
                    `;
                    container.appendChild(card);
                });
            } catch (err) {
                console.error("Error loading startups:", err);
                container.innerHTML = `<div style="text-align: center; padding: 4rem; color: var(--color-danger);">Failed to load startups: ${err.message}</div>`;
            }
        }

        function copyTemplate(escapedText) {
            const text = decodeURIComponent(escapedText);
            navigator.clipboard.writeText(text).then(() => {
                alert("Outreach email template copied to clipboard!");
            }).catch(err => {
                console.error("Failed to copy text:", err);
                alert("Failed to copy template. Please select and copy manually.");
            });
        }

        async function markReviewed(jobId) {
            const card = document.getElementById(`job-${jobId}`);
            if (card) card.classList.add('fade-out');

            try {
                const response = await fetch(`/api/jobs/${jobId}/review`, { method: 'POST' });
                const result = await response.json();
                if (result.success) {
                    setTimeout(() => {
                        loadJobs();
                        loadStats();
                    }, 400);
                } else {
                    alert("Error: " + result.error);
                    if (card) card.classList.remove('fade-out');
                }
            } catch (err) {
                alert("Request failed: " + err.message);
                if (card) card.classList.remove('fade-out');
            }
        }

        async function markApplied(jobId) {
            const card = document.getElementById(`job-${jobId}`);
            if (card) card.classList.add('fade-out');

            try {
                const response = await fetch(`/api/jobs/${jobId}/applied`, { method: 'POST' });
                const result = await response.json();
                if (result.success) {
                    setTimeout(() => {
                        loadJobs();
                        loadStats();
                    }, 400);
                } else {
                    alert("Error: " + result.error);
                    if (card) card.classList.remove('fade-out');
                }
            } catch (err) {
                alert("Request failed: " + err.message);
                if (card) card.classList.remove('fade-out');
            }
        }

        function loadDashboard() {
            loadStats();
            if (currentTab === 'status') {
                loadCompanies();
            } else if (currentTab === 'outreach') {
                loadOutreachStartups();
            } else {
                loadJobs();
            }
        }

        // Init load
        loadDashboard();
    </script>
</body>
</html>
"""

def run_server(port=8050):
    server_address = ("", port)
    httpd = ThreadingHTTPServer(server_address, DashboardHandler)
    log.info(f"Dashboard server running at: http://localhost:{port}/")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        log.info("Stopping dashboard server...")
        httpd.server_close()

if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="Careers Scraper Dashboard Server")
    parser.add_argument("--port", type=int, default=8050, help="Port to run the dashboard server on")
    args = parser.parse_args()
    run_server(args.port)
