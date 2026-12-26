import os
from dotenv import load_dotenv
load_dotenv()
def clean_key(raw):
    key = raw.strip().strip("\"'").strip()
    if key.lower().startswith("bearer "):
        key = key[7:].strip()
    return key


API_KEY = clean_key(os.getenv("GROQ_API_KEY", ""))
MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b").strip().strip("\"'")
CHUNK_SIZE = int(os.getenv("CHUNK_SIZE", 700))
CHUNK_OVERLAP = int(os.getenv("CHUNK_OVERLAP", 120))
TOP_K = int(os.getenv("TOP_K", 5))
MAX_DISTANCE = float(os.getenv("MAX_DISTANCE", 0.75))  # cosine distance
DB_DIR = os.getenv("DB_DIR", "data/chroma_db")
MAX_MB = int(os.getenv("MAX_MB", 10))
HISTORY_DB = os.getenv("HISTORY_DB", "data/history.db")
RETENTION_DAYS = int(os.getenv("RETENTION_DAYS", 90))  # 0 keeps chats forever
API_URL = os.getenv("API_URL", "http://localhost:8000")
APP_API_KEY = os.getenv("APP_API_KEY", "")  # optional shared secret for the REST API
