import os
import warnings
from pathlib import Path

from dotenv import load_dotenv

warnings.filterwarnings("ignore", message=".*SOCKS support.*")

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")


def _secret(name: str, default: str = "") -> str:
    """Read configuration from environment / .env file."""
    return os.getenv(name) or default


GEMINI_API_KEY = _secret("GEMINI_API_KEY")
GEMINI_MODEL = _secret("GEMINI_MODEL", "gemini-3.5-flash-lite")
GROQ_API_KEY = _secret("GROQ_API_KEY")
GROQ_MODEL = _secret("GROQ_MODEL", "openai/gpt-oss-120b")

(ROOT / "data").mkdir(exist_ok=True)
DATABASE_URL = _secret("DATABASE_URL", f"sqlite:///{(ROOT / 'data' / 'signal_stack.db').as_posix()}")
if DATABASE_URL.startswith("sqlite:///data/"):
    DATABASE_URL = f"sqlite:///{(ROOT / DATABASE_URL.replace('sqlite:///', '')).as_posix()}"

USER_AGENT = _secret(
    "CRAWL_USER_AGENT",
    "SignalStackBot/1.0 (research assignment; respects robots.txt)",
)
CRAWL_DELAY = float(_secret("CRAWL_DELAY_SECONDS", "1.5"))
MAX_ITEMS_PER_SOURCE = int(_secret("MAX_ITEMS_PER_SOURCE", "15"))

# Automation & access controls
ENABLE_IN_PROCESS_SCHEDULER = _secret("ENABLE_IN_PROCESS_SCHEDULER", "true").lower() not in ("0", "false", "no")
REQUIRE_CLOUD_DB = _secret("REQUIRE_CLOUD_DB", "false").lower() in ("1", "true", "yes")
APP_PASSWORD = _secret("APP_PASSWORD", "")
READ_ONLY_MODE = _secret("READ_ONLY_MODE", "false").lower() in ("1", "true", "yes")
