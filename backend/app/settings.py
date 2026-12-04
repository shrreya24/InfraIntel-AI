import os
from pathlib import Path

from dotenv import dotenv_values


ROOT = Path(__file__).resolve().parents[2]
LOCAL = dotenv_values(ROOT / ".env", encoding="utf-8-sig", interpolate=False)
MAX_PDF_BYTES = 12 * 1024 * 1024
MAX_PAGES = 150
EMBEDDING_MODEL = "sentence-transformers/all-MiniLM-L6-v2"
EMBEDDING_SIZE = 384


def setting(name, default=""):
    return os.environ.get(name) or LOCAL.get(name) or default




def hosted():
    return setting("APP_ENV").lower() == "production" or setting("RENDER").lower() in {"true", "1"}
