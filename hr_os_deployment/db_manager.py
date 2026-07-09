import os
import json
import sqlite3
import datetime

# Try to import psycopg2, but don't fail if it's not installed/needed
try:
    import psycopg2
    import psycopg2.extras
    HAS_PSYCOPG2 = True
except ImportError:
    HAS_PSYCOPG2 = False

DB_PATH = "hr_os.db"

class DatabaseManager:
    def __init__(self):
        self.is_postgres = False
        self.conn = self._get_connection()
        self._init_db()

    def _get_connection(self):
        # 1. Check for PostgreSQL env vars
        pg_host = os.environ.get("PGHOST") or os.environ.get("DB_HOST")
        pg_db = os.environ.get("PGDATABASE") or os.environ.get("DB_NAME") or "hr_os"
        pg_user = os.environ.get("PGUSER") or os.environ.get("DB_USER")
        pg_pass = os.environ.get("PGPASSWORD") or os.environ.get("DB_PASSWORD")
        pg_port = os.environ.get("PGPORT") or os.environ.get("DB_PORT") or "5432"

        if HAS_PSYCOPG2 and (pg_host or pg_user or pg_pass):
            try:
                conn_str = f"dbname={pg_db} user={pg_user} password={pg_pass} host={pg_host} port={pg_port}"
                conn = psycopg2.connect(conn_str)
                self.is_postgres = True
                print("Connected to PostgreSQL database successfully.")
                return conn
            except Exception as e:
                print(f"Failed to connect to PostgreSQL with env vars: {e}. Falling back to SQLite...")

        # 2. Try default local PostgreSQL with no password (if it runs trust authentication)
        if HAS_PSYCOPG2:
            try:
                conn = psycopg2.connect(dbname="hr_os", user="postgres", host="localhost", port="5432")
                self.is_postgres = True
                print("Connected to local PostgreSQL database 'hr_os' successfully.")
                return conn
            except Exception:
                pass

        # 3. Fallback to SQLite
        print(f"Using local SQLite database at {DB_PATH}.")
        conn = sqlite3.connect(DB_PATH)
        # Enable foreign keys for SQLite
        conn.execute("PRAGMA foreign_keys = ON;")
        return conn

    def _init_db(self):
        cursor = self.conn.cursor()
        if self.is_postgres:
            # PostgreSQL Schema
            cursor.execute("""
            CREATE TABLE IF NOT EXISTS company_intelligence (
                id SERIAL PRIMARY KEY,
                name VARCHAR(255) UNIQUE NOT NULL,
                domain VARCHAR(50) CHECK (domain IN ('software', 'hardware', 'hybrid', 'any')),
                tech_stack_json JSONB,
                culture_tone VARCHAR(50),
                values_json JSONB,
                linkedin_handle VARCHAR(255),
                linkedin_company_id VARCHAR(255),
                last_researched_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
            """)
            cursor.execute("""
            CREATE TABLE IF NOT EXISTS credentials_vault (
                id SERIAL PRIMARY KEY,
                domain VARCHAR(255) NOT NULL,
                company_id INT REFERENCES company_intelligence(id),
                username VARCHAR(255) NOT NULL,
                password_encrypted TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
            """)
            cursor.execute("""
            CREATE TABLE IF NOT EXISTS applications (
                id SERIAL PRIMARY KEY,
                company_id INT REFERENCES company_intelligence(id),
                job_url TEXT UNIQUE NOT NULL,
                job_title TEXT,
                track_used VARCHAR(50) CHECK (track_used IN ('software_ai', 'hardware_systems')),
                status VARCHAR(50) DEFAULT 'queued',
                resume_path TEXT,
                cover_letter_path TEXT,
                portal_credentials_id INT REFERENCES credentials_vault(id),
                match_score DECIMAL(5, 2),
                applied_at TIMESTAMP,
                last_updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
            """)
            cursor.execute("""
            CREATE TABLE IF NOT EXISTS outreach_logs (
                id SERIAL PRIMARY KEY,
                application_id INT REFERENCES applications(id),
                contact_name TEXT,
                contact_role TEXT,
                contact_profile_url TEXT,
                channel VARCHAR(50),
                message_content TEXT,
                status VARCHAR(50) DEFAULT 'invite_sent', -- 'invite_sent', 'connected', 'replied', 'converted'
                sent_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                last_checked_at TIMESTAMP
            );
            """)
            cursor.execute("""
            CREATE TABLE IF NOT EXISTS learned_keywords (
                id SERIAL PRIMARY KEY, -- standard structure
                keyword TEXT UNIQUE NOT NULL,
                track VARCHAR(50) CHECK (track IN ('software_ai', 'hardware_systems', 'general')),
                frequency INT DEFAULT 1,
                last_seen TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
            """)
        else:
            # SQLite Schema
            cursor.execute("""
            CREATE TABLE IF NOT EXISTS company_intelligence (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT UNIQUE NOT NULL,
                domain TEXT CHECK (domain IN ('software', 'hardware', 'hybrid', 'any')),
                tech_stack_json TEXT,
                culture_tone TEXT,
                values_json TEXT,
                linkedin_handle TEXT,
                linkedin_company_id TEXT,
                last_researched_at TEXT DEFAULT CURRENT_TIMESTAMP
            );
            """)
            cursor.execute("""
            CREATE TABLE IF NOT EXISTS credentials_vault (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                domain TEXT NOT NULL,
                company_id INTEGER REFERENCES company_intelligence(id),
                username TEXT NOT NULL,
                password_encrypted TEXT NOT NULL,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            );
            """)
            cursor.execute("""
            CREATE TABLE IF NOT EXISTS applications (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                company_id INTEGER REFERENCES company_intelligence(id),
                job_url TEXT UNIQUE NOT NULL,
                job_title TEXT,
                track_used TEXT CHECK (track_used IN ('software_ai', 'hardware_systems')),
                status TEXT DEFAULT 'queued',
                resume_path TEXT,
                cover_letter_path TEXT,
                portal_credentials_id INTEGER REFERENCES credentials_vault(id),
                match_score REAL,
                applied_at TEXT,
                last_updated_at TEXT DEFAULT CURRENT_TIMESTAMP
            );
            """)
            cursor.execute("""
            CREATE TABLE IF NOT EXISTS outreach_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                application_id INTEGER REFERENCES applications(id),
                contact_name TEXT,
                contact_role TEXT,
                contact_profile_url TEXT,
                channel TEXT,
                message_content TEXT,
                status TEXT DEFAULT 'invite_sent', -- 'invite_sent', 'connected', 'replied', 'converted'
                sent_at TEXT DEFAULT CURRENT_TIMESTAMP,
                last_checked_at TEXT
            );
            """)
            cursor.execute("""
            CREATE TABLE IF NOT EXISTS learned_keywords (
                keyword TEXT PRIMARY KEY,
                track TEXT CHECK (track IN ('software_ai', 'hardware_systems', 'general')),
                frequency INTEGER DEFAULT 1,
                last_seen TEXT DEFAULT CURRENT_TIMESTAMP
            );
            """)
        self.conn.commit()

    def get_cursor(self):
        return self.conn.cursor()

    def execute(self, query, params=None):
        cursor = self.conn.cursor()
        if params:
            cursor.execute(query, params)
        else:
            cursor.execute(query)
        self.conn.commit()
        return cursor

    def query_one(self, query, params=None):
        cursor = self.conn.cursor()
        if params:
            cursor.execute(query, params)
        else:
            cursor.execute(query)
        return cursor.fetchone()

    def query_all(self, query, params=None):
        cursor = self.conn.cursor()
        if params:
            cursor.execute(query, params)
        else:
            cursor.execute(query)
        return cursor.fetchall()

    def close(self):
        self.conn.close()
