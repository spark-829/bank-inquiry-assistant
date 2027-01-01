"""Writes the made-up customers and transactions. Same seed, same files, every time.

Run: python db/seed/generate.py
"""
import csv
import random
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).parent
FIRST = ("Alon Amihan Bayani Bituin Carlo Celeste Dalisay Diego Elena Emil Felisa Gabriel Hiraya Ines Isko "
         "Jaime Kidlat Lakan Ligaya Luz Marikit Mateo Nena Noel Paulo Rosa Sinag Tala Tomas Yumi").split()
LAST = ("Abad Aquino Bautista Castillo Cruz Delos-Santos Domingo Flores Garcia Ilagan Lim Luna Manalo "
        "Mendoza Navarro Ocampo Pascual Quinto Ramos Reyes Salazar Santos Torres Valdez Villanueva").split()
REF_LETTERS = "ABCDEFGHJKLMNPQRSTUVWXYZ"  # no I or O, which look like 1 and 0
REF_DIGITS = "23456789"
TYPES = {"transfer": (100, 50_000, 15), "bill_payment": (200, 15_000, 10), "card_payment": (50, 20_000, 0),
         "cash_in": (100, 20_000, 0), "withdrawal": (200, 20_000, 18)}
END = datetime(2027, 1, 1, tzinfo=timezone.utc)


def make_ref(rng: random.Random) -> str:
    # Letters and digits mixed, so a reference can never look like a card number or a code.
    chars = [rng.choice(REF_LETTERS) for _ in range(4)] + [rng.choice(REF_DIGITS) for _ in range(4)]
    rng.shuffle(chars)
    return "TXN-" + "".join(chars)


def generate(customers: int = 200, transactions: int = 5000, seed: int = 20270102):
    rng = random.Random(seed)
    people = []
    for i in range(1, customers + 1):
        first, last = rng.choice(FIRST), rng.choice(LAST)
        people.append([i, f"{first} {last}", f"{first}.{last}.{i}@example.com".lower()])
    rows, seen = [], set()
    while len(rows) < transactions:
        ref = make_ref(rng)
        if ref in seen:
            continue
        seen.add(ref)
        kind = rng.choice(list(TYPES))
        low, high, fee = TYPES[kind]
        # Most payments are small, a few are large.
        amount = round(low + (high - low) * rng.random() ** 3, 2)
        status = rng.choices(["completed", "pending", "failed", "reversed"], [88, 5, 5, 2])[0]
        when = END - timedelta(seconds=rng.randrange(180 * 86400))
        rows.append([ref, rng.randint(1, customers), kind, f"{amount:.2f}", f"{fee:.2f}", "PHP", status,
                     when.isoformat()])
    return people, rows


def main() -> None:
    people, rows = generate()
    for name, header, data in [
        ("customers.csv", ["id", "full_name", "email"], people),
        ("transactions.csv", ["ref", "customer_id", "type", "amount", "fee", "currency", "status", "created_at"], rows),
    ]:
        with open(HERE / name, "w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f, lineterminator="\n")
            writer.writerow(header)
            writer.writerows(data)


if __name__ == "__main__":
    main()
