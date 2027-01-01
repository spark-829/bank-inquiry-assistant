#!/bin/sh
# Starts the whole stack with stand-ins for the outside services, tests it, and removes it again.
# Needs Docker, openssl and python3. Add "keep" to leave it running.
set -eu
cd "$(dirname "$0")/.."
compose="docker compose -p inquiry-e2e --project-directory . --env-file e2e/env -f docker-compose.yml -f e2e/compose.yml"

mkdir -p e2e/tmp
if [ ! -f e2e/tmp/server.pem ]; then
  openssl req -x509 -newkey rsa:2048 -nodes -days 30 -subj "/CN=inquiry e2e" \
    -addext "keyUsage=critical,keyCertSign,cRLSign" \
    -keyout e2e/tmp/ca-key.pem -out e2e/tmp/ca.pem 2>/dev/null
  openssl req -newkey rsa:2048 -nodes -subj "/CN=mock" \
    -keyout e2e/tmp/server-key.pem -out e2e/tmp/server.csr 2>/dev/null
  printf 'subjectAltName=DNS:api.deepseek.com,DNS:api.telegram.org,DNS:api.hubapi.com\n' > e2e/tmp/ext
  openssl x509 -req -in e2e/tmp/server.csr -CA e2e/tmp/ca.pem -CAkey e2e/tmp/ca-key.pem -CAcreateserial \
    -days 30 -extfile e2e/tmp/ext -out e2e/tmp/server.pem 2>/dev/null
  chmod 644 e2e/tmp/*.pem
fi

# The workflows are tested as shipped, except that the timed ones (4 and 5) run every minute.
rm -rf e2e/tmp/n8n && cp -r n8n e2e/tmp/n8n
python3 - <<'EOF'
import json
for name in ("4-sweep", "5-daily-check"):
    path = f"e2e/tmp/n8n/workflows/{name}.json"
    workflow = json.load(open(path))
    timer = next(n for n in workflow["nodes"] if n["type"].endswith("scheduleTrigger"))
    timer["parameters"] = {"rule": {"interval": [{"field": "minutes", "minutesInterval": 1}]}}
    json.dump(workflow, open(path, "w"))
EOF

[ "${1:-}" = keep ] || trap '$compose down -v >/dev/null 2>&1' EXIT
$compose up -d --build --wait --wait-timeout 240 || { $compose logs --tail 40; exit 1; }
python3 e2e/test_flow.py "$compose" || { $compose logs --tail 40 n8n service; exit 1; }
