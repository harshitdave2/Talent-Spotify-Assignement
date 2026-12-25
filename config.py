import os
from dotenv import load_dotenv
load_dotenv()
API_KEY = os.getenv("GROQ_API_KEY", "")
MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b")
CHUNK_SIZE = int(os.getenv("CHUNK_SIZE", 700))
CHUNK_OVERLAP = int(os.getenv("CHUNK_OVERLAP", 120))
TOP_K = int(os.getenv("TOP_K", 5))
MAX_DISTANCE = float(os.getenv("MAX_DISTANCE", 0.75))  # cosine distance
DB_DIR = os.getenv("DB_DIR", "data/chroma_db")
MAX_MB = int(os.getenv("MAX_MB", 10))
