"""Settings, all read from environment variables. See .env.example."""
import os


def _get(name: str, default: str = "") -> str:
    return os.environ.get(name, "").strip() or default


DATABASE_URL = _get("DATABASE_URL")
SERVICE_TOKEN = _get("SERVICE_TOKEN")

# Turn off to send every message straight to a person, for example when the AI misbehaves.
AI_ENABLED = _get("AI_ENABLED", "true").lower() not in ("false", "0", "no", "off")
AI_BASE_URL = _get("AI_BASE_URL", "https://api.deepseek.com").rstrip("/")
AI_API_KEY = _get("AI_API_KEY")
AI_MODEL = _get("AI_MODEL", "deepseek-flash")
AI_TIMEOUT_SECONDS = float(_get("AI_TIMEOUT_SECONDS", "30"))
# US dollars per 1 million tokens, off-peak. DeepSeek doubles them in its weekday peak hours.
AI_PRICE_IN = float(_get("AI_PRICE_IN", "0.15"))
AI_PRICE_IN_CACHED = float(_get("AI_PRICE_IN_CACHED", "0.003"))
AI_PRICE_OUT = float(_get("AI_PRICE_OUT", "0.60"))

TELEGRAM_CHAT_ID = _get("TELEGRAM_CHAT_ID")
REMIND_URGENT_MINUTES = int(_get("REMIND_URGENT_MINUTES", "30"))
REMIND_MINUTES = int(_get("REMIND_MINUTES", "240"))
REMIND_LATER_MINUTES = 1440  # after three unanswered asks, once a day

# The form refuses more than this, so nobody can run up the AI bill or flood Telegram.
MAX_MESSAGES_PER_HOUR = int(_get("MAX_MESSAGES_PER_HOUR", "60"))
N8N_WEBHOOK_URL = _get("N8N_WEBHOOK_URL")
