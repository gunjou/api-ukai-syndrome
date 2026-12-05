# api/utils/config.py
import os
import pytz
from datetime import datetime
from dotenv import load_dotenv
from sqlalchemy import create_engine


load_dotenv()

# === Konfigurasi CDN === #
CDN_UPLOAD_URL = os.getenv("CDN_UPLOAD_URL")
CDN_API_KEY = os.getenv("CDN_API_KEY")

# === Konfigurasi R2 (video) === #
R2_ENDPOINT = os.getenv("R2_ENDPOINT")
R2_BUCKET = os.getenv("R2_BUCKET")
R2_ACCESS_KEY_ID = os.getenv("R2_ACCESS_KEY_ID")
R2_SECRET_ACCESS_KEY = os.getenv("R2_SECRET_ACCESS_KEY")
R2_QUOTA_BYTES = int(float(os.getenv("R2_QUOTA_GB", "20")) * 1024**3)
VIDEO_MAX_BYTES = int(float(os.getenv("VIDEO_MAX_GB", "2")) * 1024**3)
VIDEO_URL_EXPIRES = int(os.getenv("VIDEO_URL_EXPIRES", "10800"))
# Ukuran potongan upload; harus < 100 MB (batas body request Cloudflare proxy).
VIDEO_PART_BYTES = int(float(os.getenv("VIDEO_PART_MB", "32")) * 1024**2)

# === Konfigurasi AI === #

# === Konfigurasi Database === #
host = os.getenv("DB_HOST", "localhost")
port = os.getenv("DB_PORT", "5432")
dbname = os.getenv("DB_NAME")
username = os.getenv("DB_USER")
password = os.getenv("DB_PASS")

DATABASE_URL = f'postgresql+psycopg2://{username}:{password}@{host}:{port}/{dbname}'

# ⛽️ Engine dibuat sekali dan dipakai ulang (pool aman)
engine = create_engine(
    DATABASE_URL,
    pool_size=10,
    max_overflow=5,
    pool_timeout=30,
    pool_recycle=1800,
    pool_pre_ping=True  # opsional tapi direkomendasikan
)

def get_connection():
    return engine

# === Mencari Timestamp WITA === #
def get_wita():
    # wita = pytz.timezone('Asia/Makassar')
    wib = pytz.timezone('Asia/Jakarta')
    now_wita = datetime.now(wib)
    return now_wita.replace(tzinfo=None)

# === Mencari Timestamp WIB === #
def get_wib():
    wib = pytz.timezone('Asia/Jakarta')
    now_wita = datetime.now(wib)
    return now_wita.replace(tzinfo=None)