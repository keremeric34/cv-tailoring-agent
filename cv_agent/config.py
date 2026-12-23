"""Ayarlar: .env dosyasından okunur."""
import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

API_KEY = os.environ.get("GEMINI_API_KEY", "").strip()
MODEL = os.environ.get("CV_AGENT_MODEL") or "gemini-3.5-flash-lite"
THINKING = os.environ.get("CV_AGENT_THINKING") or "medium"
MAX_TOKENS = 32000

TRACKER_PATH = ROOT / "data" / "basvurular.csv"
DEMO_DIR = ROOT / "demo"
