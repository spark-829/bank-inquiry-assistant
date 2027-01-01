# Bank Inquiry Assistant

A customer writes to a made-up mobile bank. Plain code hides card numbers and codes, AI sorts the message, a person approves it in Telegram, and it becomes a HubSpot ticket. Every step is logged.

This is a personal portfolio project. Bughaw Bank, its customers and its transactions are made up, and no real bank uses this. AI (Claude) wrote most of the code.

```
Customer form (Python, FastAPI)
  |  hides card numbers, PINs, one-time codes and passwords, then saves the message
  v
n8n  <-- receives only the message id
  |  1. Python service: AI sorts the message, and the answer must fit a fixed schema
  |  2. Telegram: a person approves or rejects
  |  3. HubSpot: contact and ticket, only if approved
  |  4. Every 5 minutes: picks up anything that got stuck
  |  5. Every morning: checks that HubSpot and the database agree
  v
Postgres (schema "inquiry"): messages, approvals, HubSpot ids and a log of every step
```

## What works now

This is the first version. It sorts messages and saves approved ones. It doesn't reply to customers yet.

| Part | State |
|---|---|
| Form, sorting, Telegram approval, HubSpot contact and ticket | Built, tested with stand-ins for the outside services |
| Help page search and drafted replies | Not built |
| Accuracy score on the Banking77 questions | Not built, so there is no accuracy number yet |
| MCP server, Make | Not built |

## Run it

You need Docker, a [DeepSeek key](https://platform.deepseek.com/api_keys) with a little credit, a Telegram bot and a free HubSpot account.

1. Copy `.env.example` to `.env` and fill it in. For `SERVICE_TOKEN`, type any long random text.
2. In HubSpot, go to Development > Keys > Service keys and create a key with these scopes: `crm.objects.contacts.read`, `crm.objects.contacts.write`, `crm.objects.tickets.read`, `crm.objects.tickets.write`, `crm.objects.deals.read`, `crm.objects.deals.write`, and `tickets` if it is listed.
3. In Telegram, message @BotFather, send `/newbot` and copy the token. Send your new bot any message, then find your chat id:
   ```
   docker compose run --rm check telegram-id
   ```
4. Test every key. This also adds six fields to HubSpot tickets:
   ```
   docker compose run --rm check
   ```
5. Start it:
   ```
   docker compose up -d --build
   ```
6. Open the form at <http://127.0.0.1:8000/form>. The workflows are at <http://127.0.0.1:5678>.

The Approve and Reject buttons open on the PC that runs this, so use Telegram on that PC. Tapping them on a phone does nothing.

Each time n8n starts, it loads the workflows from this folder again. If you change one in n8n, export it here first or the change is lost.

To see how the AI sorts the 20 practice messages (needs the DeepSeek key, costs well under a cent by our estimate):

```
docker compose exec service python -m app.practice
```

## Security and reliability

[docs/security-and-reliability.md](docs/security-and-reliability.md) lists each control, the bank rule or guide behind it, and the test that proves it. It also lists what is missing.

## Tests

```
pip install -r service/requirements-dev.txt
docker run -d -p 127.0.0.1:55432:5432 -e POSTGRES_PASSWORD=postgres -e POSTGRES_DB=inquiry_test pgvector/pgvector:pg17
python -m pytest service/tests

./e2e/run.sh
```

The first set tests the Python service against a real Postgres. The second starts the whole stack, sends forms, taps the Telegram buttons, and switches off HubSpot, the AI, Telegram and n8n in turn. It uses stand-ins for the three outside services, so it needs no keys and costs nothing.

## Where things are

| Folder | What is in it |
|---|---|
| `service/app` | The Python service. `redact.py` hides secrets, `extract.py` talks to the AI, `main.py` holds the form and the API |
| `n8n/workflows` | The five workflows, as JSON without any keys |
| `supabase/migrations` | The database tables and access rules |
| `db/seed` | 200 made-up customers and 5,000 transactions, and the script that makes them |
| `data` | 20 practice messages |
| `docs` | [How it works](docs/how-it-works.md), [labelling rules](docs/labelling-rules.md), security |

## Use Supabase instead of the local database

1. Run the file in `supabase/migrations` in the SQL editor.
2. Run `alter role inquiry_app login password 'a long random password';`
3. In `.env`, delete the `COMPOSE_PROFILES` line and set `DATABASE_URL`. Use the session pooler address, with the user name `inquiry_app.YOUR_PROJECT_REF`.

Keep the `inquiry` schema out of the API settings. The role gets rights on this schema only, on top of the few that every Postgres role has. This setup has not been tried against Supabase yet.
