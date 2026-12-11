"""
config.py - one place for every setting and file path.

Secrets (database password, API keys, Google credentials) are read from
backend/.env (or real environment variables). They are NEVER written in the
code, the React app or the seed files.
"""

import os
import re
import secrets as _secrets
from pathlib import Path

from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parent.parent      # .../backend
PROJECT_DIR = BACKEND_DIR.parent

load_dotenv(BACKEND_DIR / ".env")

# ---------------------------------------------------------------- paths
SEED_DIR = BACKEND_DIR / "seed"
CAMPUS_SEED_CSV = SEED_DIR / "campus_info.csv"
ROOM_SEED_CSV = SEED_DIR / "campus_data_migrated.csv"
REPORTS_DIR = BACKEND_DIR / "reports"        # generated PDF files
UPLOAD_DIR = Path(os.getenv("UPLOAD_DIR", str(BACKEND_DIR / "uploads"))).expanduser()
# Optional sanitized document-template images used only as visual references during
# registration screening. These are server-side settings and do not affect API clients.
REGISTRATION_ID_FRONT_REFERENCE = Path(os.getenv(
    "REGISTRATION_ID_FRONT_REFERENCE", str(BACKEND_DIR / "seed" / "registration_id_front_reference.jpg")
)).expanduser()
REGISTRATION_ID_BACK_REFERENCE = Path(os.getenv(
    "REGISTRATION_ID_BACK_REFERENCE", str(BACKEND_DIR / "seed" / "registration_id_back_reference.jpg")
)).expanduser()
REGISTRATION_COR_REFERENCE = Path(os.getenv(
    "REGISTRATION_COR_REFERENCE", str(BACKEND_DIR / "seed" / "registration_cor_reference.jpg")
)).expanduser()
# Optional durable object storage for uploaded report photos (Cloudinary).
CLOUDINARY_CLOUD_NAME = os.getenv("CLOUDINARY_CLOUD_NAME", "").strip()
CLOUDINARY_API_KEY = os.getenv("CLOUDINARY_API_KEY", "").strip()
CLOUDINARY_API_SECRET = os.getenv("CLOUDINARY_API_SECRET", "").strip()
# Optional override for plans where Cloudinary does not return a storage allowance.
CLOUDINARY_STORAGE_LIMIT_BYTES = int(os.getenv("CLOUDINARY_STORAGE_LIMIT_BYTES", "0") or 0)
# Require private object storage for new registration evidence in production.
REGISTRATION_STORAGE_REQUIRED = os.getenv("REGISTRATION_STORAGE_REQUIRED", "false").strip().lower() in ("1", "true", "yes")
FRONTEND_DIST = PROJECT_DIR / "frontend" / "dist"


# ------------------------------------------------------------- database
def _database_url():
    url = os.getenv("DATABASE_URL", "postgresql://campus:campus@localhost:5432/campusense").strip()
    # SQLAlchemy needs to be told to use the psycopg (v3) driver.
    if url.startswith("postgres://"):
        url = "postgresql://" + url[len("postgres://"):]
    if url.startswith("postgresql://"):
        url = "postgresql+psycopg://" + url[len("postgresql://"):]
    return url


DATABASE_URL = _database_url()
# Optional Neon storage allowance (bytes), set to the plan limit for capacity alerts.
NEON_STORAGE_LIMIT_BYTES = int(os.getenv("NEON_STORAGE_LIMIT_BYTES", "0") or 0)

# ------------------------------------------------------------- settings
# ---- AI providers, tried in this order: Hugging Face > Cloudflare > Groq > Google > OpenRouter
# (a provider without a key is skipped). See backend/.env.example.
MODEL = os.getenv("MODEL")                 # older names, still work for Hugging Face
API_KEY = os.getenv("API_KEY")
HUGGINGFACE_API_KEY = (os.getenv("HF_API_KEY") or os.getenv("HUGGINGFACE_API_KEY") or API_KEY or "").strip()
HUGGINGFACE_MODEL = os.getenv("HF_MODEL") or os.getenv("HUGGINGFACE_MODEL") or MODEL

CLOUDFLARE_API_KEY = (os.getenv("CLOUDFLARE_API_KEY") or os.getenv("CLOUDFLARE_API_TOKEN") or "").strip()
CLOUDFLARE_ACCOUNT_ID = (os.getenv("CLOUDFLARE_ACCOUNT_ID") or "").strip()
CLOUDFLARE_MODEL = os.getenv("CLOUDFLARE_MODEL")

GROQ_API_KEY = (os.getenv("GROQ_API_KEY") or "").strip()
GROQ_MODEL = os.getenv("GROQ_MODEL")
GROQ_STT_MODEL = (os.getenv("GROQ_STT_MODEL") or "whisper-large-v3").strip()

GOOGLE_API_KEY = (os.getenv("GOOGLE_API_KEY") or os.getenv("GEMINI_API_KEY") or "").strip()
GOOGLE_MODEL = os.getenv("GOOGLE_MODEL") or os.getenv("GEMINI_MODEL")

OPENROUTER_API_KEY = (os.getenv("OPENROUTER_API_KEY") or "").strip()
OPENROUTER_MODEL = os.getenv("OPENROUTER_MODEL")

# Optional Apify Actor used to retrieve current Philippine repair/material price pages.
# Defaults to Apify's Google Search Results Scraper; override the Actor if using a custom one.
APIFY_API_TOKEN = (os.getenv("APIFY_API_TOKEN") or "").strip()
APIFY_PRICE_ACTOR = (os.getenv("APIFY_PRICE_ACTOR") or "apify/google-search-scraper").strip()

# ---- photo analysis (vision-language models). Optional: each can list several models,
# comma separated. Defaults are in model/systemAi.py (free-tier / open-source models first).
HF_VISION_MODEL = os.getenv("HF_VISION_MODEL")
CLOUDFLARE_VISION_MODEL = os.getenv("CLOUDFLARE_VISION_MODEL")
OPENROUTER_VISION_MODEL = os.getenv("OPENROUTER_VISION_MODEL")
GROQ_VISION_MODEL = os.getenv("GROQ_VISION_MODEL")
GOOGLE_VISION_MODEL = os.getenv("GOOGLE_VISION_MODEL")

GOOGLE_CLIENT_ID = os.getenv("GOOGLE_CLIENT_ID")
GOOGLE_CLIENT_SECRET = os.getenv("GOOGLE_CLIENT_SECRET")

# Brevo is the primary sender; Gmail API OAuth is only used when Brevo reaches its quota.
BREVO_API_KEY = (os.getenv("BREVO_API_KEY") or "").strip()
BREVO_SENDER_EMAIL = (os.getenv("BREVO_SENDER_EMAIL") or "").strip()
BREVO_SENDER_NAME = (os.getenv("BREVO_SENDER_NAME") or "NEMSAI").strip()

GMAIL_CLIENT_ID = (os.getenv("GMAIL_CLIENT_ID") or "").strip()
GMAIL_CLIENT_SECRET = (os.getenv("GMAIL_CLIENT_SECRET") or "").strip()
GMAIL_REFRESH_TOKEN = (os.getenv("GMAIL_REFRESH_TOKEN") or "").strip()
GMAIL_SENDER_EMAIL = (os.getenv("GMAIL_SENDER_EMAIL") or "nemsai2026@gmail.com").strip()
ACCOUNT_REVIEW_EMAIL = (os.getenv("ACCOUNT_REVIEW_EMAIL") or "nemsai2026@gmail.com").strip().lower()

SECRET_KEY = os.getenv("SECRET_KEY")

# The address people open in the browser. Google redirects back to
#   <PUBLIC_URL>/api/auth/callback      (add this exact URL in Google Cloud Console)
# Production: the FastAPI port (http://localhost:8000) or your https domain.
# Development with the Vite dev server: http://localhost:5173
PUBLIC_URL = os.getenv("PUBLIC_URL", "http://localhost:8000").strip().rstrip("/")

# Only accounts ending with this domain may sign in
ALLOWED_DOMAIN = os.getenv("ALLOWED_EMAIL_DOMAIN", "nemsu.edu.ph").strip().lower().lstrip("@")

# Set COOKIE_SECURE=true when the site runs on HTTPS (production)
COOKIE_SECURE = os.getenv("COOKIE_SECURE", "false").strip().lower() in ("1", "true", "yes")

SESSION_HOURS = 8
# Android app: how long its bearer token stays valid (deactivating a user still
# blocks them immediately, because the user is re-read from the database every request).
MOBILE_TOKEN_DAYS = int(os.getenv("MOBILE_TOKEN_DAYS", "14"))
FACE_LOGIN_MATCH_THRESHOLD = float(os.getenv("FACE_LOGIN_MATCH_THRESHOLD", "0.363"))
MAX_UPLOAD_MB = 5
# Unsent photo-report drafts (photo + AI check) are deleted after this many hours.
PHOTO_DRAFT_HOURS = max(1, int(os.getenv("PHOTO_DRAFT_HOURS", "24")))
# Saved chats are deleted automatically after this many days (default 3).
CHAT_HISTORY_DAYS = max(1, int(os.getenv("CHAT_HISTORY_DAYS", "3")))


# ---------------------------------------------------- secret admin login URL
# The admin signs in (email + password) at:  /admin/login/<ADMIN_LOGIN_SECRET>
def _load_login_secret():
    """
    1) ADMIN_LOGIN_SECRET in .env wins (8+ characters: letters, numbers, - _ ).
    2) Otherwise a random one is created once and kept in backend/.admin_login_secret.
    """
    raw = (os.getenv("ADMIN_LOGIN_SECRET") or "").strip().strip("/")
    if raw:
        if not re.fullmatch(r"[A-Za-z0-9_-]{8,}", raw):
            raise RuntimeError("ADMIN_LOGIN_SECRET must be 8+ characters: "
                               "letters, numbers, - or _ only.")
        if raw.lower() in ("admin", "login", "password"):
            raise RuntimeError("ADMIN_LOGIN_SECRET is too easy to guess. Pick another.")
        return raw
    store = BACKEND_DIR / ".admin_login_secret"
    if store.exists() and store.read_text().strip():
        return store.read_text().strip()
    generated = _secrets.token_urlsafe(18)
    store.write_text(generated)
    print("\nNEW secret admin login created (saved in backend/.admin_login_secret)\n")
    return generated


ADMIN_LOGIN_SECRET = _load_login_secret()
ADMIN_LOGIN_URL = f"/admin/login/{ADMIN_LOGIN_SECRET}"

ADMIN_MIN_PASSWORD = 10                     # characters
ADMIN_MAX_FAILS = 5                         # wrong tries ...
ADMIN_LOCK_SECONDS = 15 * 60                # ... then locked for 15 minutes


def admin_password():
    """Admin password from .env (ADMIN_PASSWORD). Empty = not set."""
    return os.getenv("ADMIN_PASSWORD", "")


def admin_emails():
    """Return the set of authorized administrator emails (lower-case)."""
    raw = os.getenv("ADMIN_EMAILS", "")
    admins = {email.strip().lower() for email in raw.split(",") if email.strip()}
    return admins | super_admin_emails()


def super_admin_emails():
    """Bootstrap super administrators from the deployment environment."""
    raw = os.getenv("SUPER_ADMIN_EMAILS", "")
    return {email.strip().lower() for email in raw.split(",") if email.strip()}


def report_admin_routing():
    """Category-to-admin map from REPORT_ADMIN_ROUTING (e.g. Safety=staff@example.edu,Maintenance=...)."""
    raw = os.getenv("REPORT_ADMIN_ROUTING", "")
    routes = {}
    for item in re.split(r"[,;]", raw):
        category, separator, email = item.partition("=")
        if separator and category.strip() and email.strip():
            routes[category.strip().lower()] = email.strip().lower()
    return routes


def ensure_folders():
    for folder in (UPLOAD_DIR, REPORTS_DIR / "faculty", REPORTS_DIR / "concerns",
                   REPORTS_DIR / "reports", REPORTS_DIR / "feedback"):
        folder.mkdir(parents=True, exist_ok=True)


# ------------------------------------------------- Legacy NEMSU collector settings
# Website collection and chatbot retrieval are disabled. Retained only for compatibility with
# the archival collector code; setting these values does not enable collection endpoints.
NEMSU_NEWS_BASE = os.getenv("NEMSU_NEWS_BASE", "https://nemsu.edu.ph").strip().rstrip("/")
NEMSU_MEMO_BASE = os.getenv("NEMSU_MEMO_BASE", "https://memo.nemsu.edu.ph").strip().rstrip("/")
# how many newsroom / memo list pages one sync checks (up to 30 pages)
NEMSU_NEWS_PAGES = int(os.getenv("NEMSU_NEWS_PAGES", "30"))
# max number of linked public pages the official-site crawler visits each sync
NEMSU_CRAWL_MAX_PAGES = int(os.getenv("NEMSU_CRAWL_MAX_PAGES", "300"))
NEMSU_CRAWL_MAX_DEPTH = int(os.getenv("NEMSU_CRAWL_MAX_DEPTH", "4"))
# upper limit of NEW articles saved per sync, so one run stays short
NEMSU_MAX_NEW_PER_SYNC = int(os.getenv("NEMSU_MAX_NEW_PER_SYNC", "25"))
NEMSU_COLLECT_DELAY = float(os.getenv("NEMSU_COLLECT_DELAY", "1.0"))     # seconds between requests
NEMSU_COLLECT_TIMEOUT = float(os.getenv("NEMSU_COLLECT_TIMEOUT", "20"))
# Legacy scheduler token; the scheduled collection endpoint currently returns HTTP 410.
NEMSU_SYNC_TOKEN = os.getenv("NEMSU_SYNC_TOKEN", "").strip()
# Legacy source list used only by archival collector code; chatbot retrieval ignores these sources.
NEMSU_SOURCES = [x.strip().lower() for x in os.getenv("NEMSU_SOURCES", "news,memo,page").split(",") if x.strip()]
