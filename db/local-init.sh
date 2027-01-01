#!/bin/sh
# Runs once, when the local Postgres container starts with an empty disk.
set -eu
for f in /migrations/*.sql; do
  psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" -f "$f"
done
psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" \
  -c "alter role inquiry_app login password 'inquiry_local'"
