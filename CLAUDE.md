# CLAUDE.md

Bank Inquiry Assistant, a portfolio project for a made-up bank. Python service (FastAPI, psycopg), n8n workflows,
Postgres or Supabase (schema `inquiry`), DeepSeek, Telegram, HubSpot. Start with `README.md` and `docs/how-it-works.md`.

## Commands

- Unit tests: `python -m pytest service/tests` (needs the test Postgres from the README). One file while iterating.
- Full test: `./e2e/run.sh` (Docker, several minutes). Run it once, after changes to `n8n/`, `docker-compose.yml` or the API.

## Rules

- The repo is public. Never commit keys, real bank or personal data, or the names of companies Vic applied to.
- The customer's original text must never leave `receive()` in `service/app/main.py`. Redact first, always.
- Nothing may be sent or saved to HubSpot without a row in `inquiry.approvals`.
- The AI gets no tools that write or send. Decisions live in the Python service, n8n only moves messages.
- Every HubSpot and database write must be safe to repeat.
- Database changes: a new idempotent file in `supabase/migrations/`, with row-level security and grants for `inquiry_app`.
- n8n workflows: change them in n8n, export the JSON, and check that it holds no keys.
- README numbers must come from a run. Don't claim a tool or a result that isn't there.
- Saving tokens: read only the files a task needs, never read `db/seed/*.csv`, pipe long output through `tail`.
  One feature per thread. Small fixes skip the reviewer.
