"""Shared helpers: DB connection settings (override with environment variables)."""
import os
import psycopg2

try:   # optional: load settings from a .env file in the project root
    from dotenv import load_dotenv
    load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".env"))
except ImportError:
    pass

DSN = dict(
    host=os.getenv("PGHOST", "localhost"),
    port=int(os.getenv("PGPORT", "5433")),
    user=os.getenv("PGUSER", "postgres"),
    password=os.getenv("PGPASSWORD", "postgres"),
    dbname=os.getenv("PGDATABASE", "crossmedia"),
)

RESULTS_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "results")
os.makedirs(RESULTS_DIR, exist_ok=True)


def connect(autocommit=True):
    conn = psycopg2.connect(**DSN, options="-c search_path=cm,public")
    conn.autocommit = autocommit
    return conn
