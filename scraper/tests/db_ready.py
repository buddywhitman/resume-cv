"""The database a test may use, or "" when there is none. Some suites put a DATABASE_URL into the environment that leads
nowhere, so having one is not enough."""
import os


def dsn() -> str:
    url = os.environ.get("DATABASE_URL", "")
    if not url:
        return ""
    try:
        import psycopg2
        psycopg2.connect(url, connect_timeout=2).close()
        return url
    except Exception:
        return ""
