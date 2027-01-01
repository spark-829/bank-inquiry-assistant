"""Runs the 20 practice messages through the real AI and compares them with the expected answers.

Saves nothing to the database. Run: docker compose exec service python -m app.practice
"""
import json
import os
import sys
from pathlib import Path

from . import ai
from .extract import extract
from .redact import redact

FILE = Path(os.environ.get("DATA_DIR", "/data")) / "practice_messages.jsonl"


def main() -> int:
    total, valid, right = ai.Usage(), 0, {"topic": 0, "urgency": 0, "transaction_ref": 0}
    rows = [json.loads(line) for line in FILE.read_text(encoding="utf-8").splitlines() if line.strip()]
    for row in rows:
        result, usage, error = extract(redact(row["message"])[0])
        total += usage
        if error:
            print(f"{row['id']}  NO VALID ANSWER  {error}")
            continue
        valid += 1
        misses = []
        for field in right:
            got = getattr(result, field)
            right[field] += got == row[field]
            if got != row[field]:
                misses.append(f"{field}: expected {row[field]}, got {got}")
        print(f"{row['id']}  {'ok' if not misses else 'DIFFERENT  ' + '; '.join(misses)}")
    print(f"\nValid answers: {valid} of {len(rows)}")
    for field, count in right.items():
        print(f"{field}: {count} of {len(rows)} match")
    print(f"Tokens: {total.tokens_in} in, {total.tokens_out} out. Cost: ${total.cost_usd:.5f}")
    return 0 if valid == len(rows) else 1


if __name__ == "__main__":
    sys.exit(main())
