"""All tunables come from env vars so the trained model and thresholds can be swapped without code changes."""
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
try:  # .env is optional; real keys live only there (never in code)
    from dotenv import load_dotenv
    load_dotenv(BASE_DIR / ".env")
except ImportError:
    pass
DATA_DIR = Path(os.getenv("DATA_DIR") or BASE_DIR / "data")  # empty value in .env = default
IMAGE_DIR = DATA_DIR / "images"
DB_PATH = DATA_DIR / "qc.sqlite3"

MODEL_PATH = os.getenv("MODEL_PATH") or str(BASE_DIR / "models" / "best.pt")
DEVICE = os.getenv("DEVICE", "cpu")  # "cpu" or "0" for first GPU
IMG_SIZE = int(os.getenv("IMG_SIZE", "640"))

# Detections below CONF_MIN are ignored as noise.
CONF_MIN = float(os.getenv("CONF_MIN", "0.25"))
# Detections between CONF_MIN and CONF_HIGH are "ambiguous" -> human review.
CONF_HIGH = float(os.getenv("CONF_HIGH", "0.60"))
# Defect area (fraction of image) above which severity is raised one level.
AREA_UPGRADE = float(os.getenv("AREA_UPGRADE", "0.03"))

SECRET_KEY = os.getenv("SECRET_KEY", "change-me-in-production")
TOKEN_TTL_HOURS = int(os.getenv("TOKEN_TTL_HOURS", "12"))
TIMEZONE = os.getenv("TZ_NAME", "Asia/Ho_Chi_Minh")

# Gemini: explanation + 5-Whys/Ishikawa cause suggestion only (text only, the image is never sent out).
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
GEMINI_MODEL = os.getenv("GEMINI_MODEL") or "gemini-flash-latest"
GEMINI_TIMEOUT_S = float(os.getenv("GEMINI_TIMEOUT_S", "8"))       # JSON calls
GEMINI_STREAM_TIMEOUT_S = float(os.getenv("GEMINI_STREAM_TIMEOUT_S", "30"))
# Pluggable LLM brain: "gemini" (cloud API, google-genai SDK) or "openai_compat" (any OpenAI-compatible endpoint,
# e.g. Ollama / vLLM / LM Studio running inside the factory network: base_url + model, key optional).
# The agent, tools and data stay on-prem either way; only the text-reasoning backend is swapped.
LLM_PROVIDER = os.getenv("LLM_PROVIDER", "gemini")
LLM_BASE_URL = os.getenv("LLM_BASE_URL", "")      # e.g. http://localhost:11434/v1 (Ollama)
LLM_MODEL = os.getenv("LLM_MODEL", "")            # e.g. qwen2.5:7b-instruct
LLM_API_KEY = os.getenv("LLM_API_KEY", "")
AGENT_MAX_STEPS = int(os.getenv("AGENT_MAX_STEPS", "5"))
# Multimodal is opt-in: only a small crop of the defect region (<=256 px) is ever sent, never the full image.
LLM_SEND_IMAGE = os.getenv("LLM_SEND_IMAGE", "0") == "1"
# Station safety: any error or a detection slower than this -> HOLD + NEEDS_REVIEW.
INSPECT_TIMEOUT_S = float(os.getenv("INSPECT_TIMEOUT_S", "3"))
STATIONS = [s.strip() for s in os.getenv("STATIONS", "QC-01,QC-02,QC-03").split(",") if s.strip()]
INBOX_DIR = DATA_DIR / "station_inbox"
INBOX_POLL_S = float(os.getenv("INBOX_POLL_S", "1"))
DOCS_DIR = BASE_DIR / "docs"
REPORTS_DIR = BASE_DIR / "reports"
MODELS_DIR = BASE_DIR / "models"
SUPERVISOR_ENABLED = os.getenv("SUPERVISOR_ENABLED", "1") == "1"
SETTINGS_FILE = DATA_DIR / "settings.json"

CLASSES = ["pouch_contamination", "pouch_dent", "pouch_fold", "pouch_scratch"]
CLASS_VI = {
    "pouch_contamination": "Nhiễm bẩn / dị vật",
    "pouch_dent": "Móp",
    "pouch_fold": "Gấp / nhăn vỏ",
    "pouch_scratch": "Xước",
}
# Base severity per class: 1=minor, 2=major, 3=critical.
BASE_SEVERITY = {
    "pouch_contamination": 1,
    "pouch_scratch": 1,
    "pouch_fold": 2,
    "pouch_dent": 2,
}
SEVERITY_NAME = {1: "minor", 2: "major", 3: "critical"}

# Demo accounts. Override with USERS="user:pass:role:Display Name,..."
_default_users = "worker:worker123:worker:Công nhân trạm QC,lead:lead123:lead:Trưởng QC"
USERS = {}
for item in os.getenv("USERS", _default_users).split(","):
    u, p, r, n = item.split(":", 3)
    USERS[u] = {"password": p, "role": r, "name": n}

IMAGE_DIR.mkdir(parents=True, exist_ok=True)
INBOX_DIR.mkdir(parents=True, exist_ok=True)
