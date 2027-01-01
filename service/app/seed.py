"""Loads the made-up customers and transactions. Safe to run again. Run: python -m app.seed"""
import csv
import os
from pathlib import Path

import psycopg

from . import config

SEED_DIR = Path(os.environ.get("SEED_DIR", "/seed"))


def load(conn: psycopg.Connection) -> None:
    for table in ("customers", "transactions"):
        with open(SEED_DIR / f"{table}.csv", newline="", encoding="utf-8") as f:
            header, *rows = csv.reader(f)
        marks = ", ".join(["%s"] * len(header))
        with conn.cursor() as cursor:
            cursor.executemany(f"insert into inquiry.{table} ({', '.join(header)}) values ({marks}) "
                               "on conflict do nothing", rows)
            print(f"{table}: {len(rows)} in the file, {cursor.rowcount} added")


if __name__ == "__main__":
    with psycopg.connect(config.DATABASE_URL) as connection:
        load(connection)
