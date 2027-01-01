"""The one place that talks to the AI provider. Any OpenAI-compatible API works by changing .env."""
import json
import time
from dataclasses import dataclass
from datetime import datetime, timezone

import httpx

from . import config


class AiError(Exception):
    """The provider could not be reached or its reply was not usable. Never holds customer text."""


@dataclass
class Usage:
    tokens_in: int = 0
    tokens_out: int = 0
    cost_usd: float = 0.0

    def __add__(self, other: "Usage") -> "Usage":
        return Usage(self.tokens_in + other.tokens_in, self.tokens_out + other.tokens_out,
                     self.cost_usd + other.cost_usd)


def is_peak(now: datetime) -> bool:
    """DeepSeek's peak hours: weekdays 01:00-04:00 and 06:00-10:00 UTC. Chinese holidays are ignored."""
    now = now.astimezone(timezone.utc)
    return now.weekday() < 5 and (1 <= now.hour < 4 or 6 <= now.hour < 10)


def cost_usd(tokens_in: int, tokens_cached: int, tokens_out: int, now: datetime) -> float:
    price = ((tokens_in - tokens_cached) * config.AI_PRICE_IN + tokens_cached * config.AI_PRICE_IN_CACHED
             + tokens_out * config.AI_PRICE_OUT) / 1_000_000
    return price * (2 if is_peak(now) else 1)


def ask_json(system: str, user: str) -> tuple[str, Usage]:
    """Sends one request and returns the raw answer text. The caller must check it."""
    body = {
        "model": config.AI_MODEL,
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        "response_format": {"type": "json_object"},
        "max_tokens": 1000,
        "temperature": 0,
    }
    if "deepseek" in config.AI_MODEL:
        body["thinking"] = {"type": "disabled"}  # on by default, slower, and not needed for sorting
    try:
        response = httpx.post(f"{config.AI_BASE_URL}/chat/completions", json=body, timeout=config.AI_TIMEOUT_SECONDS,
                              headers={"Authorization": f"Bearer {config.AI_API_KEY}"})
        response.raise_for_status()
        data = response.json()
        answer = data["choices"][0]["message"]["content"] or ""
        used = data.get("usage") or {}
        tokens_in, tokens_out = int(used.get("prompt_tokens") or 0), int(used.get("completion_tokens") or 0)
        cached = int(used.get("prompt_cache_hit_tokens") or 0)
    except httpx.HTTPStatusError as e:
        if e.response.status_code == 429:
            time.sleep(1)
        raise AiError(f"AI provider answered HTTP {e.response.status_code}") from None
    except httpx.HTTPError as e:
        raise AiError(f"AI provider could not be reached ({type(e).__name__})") from None
    except (json.JSONDecodeError, KeyError, IndexError, TypeError, ValueError, AttributeError):
        raise AiError("AI provider sent a reply in an unknown format") from None
    return answer, Usage(tokens_in, tokens_out, cost_usd(tokens_in, cached, tokens_out, datetime.now(timezone.utc)))
