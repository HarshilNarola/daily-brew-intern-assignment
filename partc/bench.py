"""Answer the README question with measurements: is search still fast at 1 lakh orders?

Run from the repo root:  python partc/bench.py
Builds throw-away SQLite databases with 1,000 and 1,00,000 orders (same shape as
orders.csv), then times the three searches the tool does, WITH and WITHOUT indexes.
Nothing here touches partc/wismo.db.
"""
import random
import sqlite3
import statistics
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import db  # noqa: E402

random.seed(7)
N_QUERIES = 300


def make_db(n_orders, indexed):
    conn = db.connect(":memory:")
    schema = db.SCHEMA if indexed else "\n".join(
        line for line in db.SCHEMA.splitlines() if not line.strip().startswith("CREATE INDEX")
        and not line.strip().startswith("CREATE UNIQUE INDEX"))
    conn.executescript(schema)
    phones = [str(random.randint(6_000_000_000, 9_999_999_999)) for _ in range(max(n_orders // 2, 1))]
    rows = []
    for i in range(n_orders):
        rows.append((f"DB{100000 + i}", random.choice(phones), "Test User",
                     f"2026-{random.randint(1, 11):02d}-{random.randint(1, 28):02d}T10:00:00",
                     "delivered", "Delhivery", f"DL{1000000 + i}", "560034", "Cold Brew 6-pack x1", 540,
                     "2026-01-01T00:00:00", "2026-01-05T00:00:00"))
    conn.executemany("INSERT INTO orders VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", rows)
    conn.commit()
    used_phones = sorted({r[1] for r in rows})  # only phones that really have orders
    return conn, used_phones, n_orders


def time_searches(conn, phones, n):
    queries = {
        "phone": [random.choice(phones) for _ in range(N_QUERIES)],
        "order_id": [f"DB{100000 + random.randrange(n)}" for _ in range(N_QUERIES)],
        "awb": [f"DL{1000000 + random.randrange(n)}" for _ in range(N_QUERIES)],
    }
    out = {}
    for kind, qs in queries.items():
        times = []
        for q in qs:
            t0 = time.perf_counter()
            r = db.search(conn, q)
            times.append((time.perf_counter() - t0) * 1000)
            assert r["orders"], (kind, q)
        out[kind] = statistics.median(times)
    return out


def plan(conn, sql, arg):
    return " | ".join(r[3] for r in conn.execute("EXPLAIN QUERY PLAN " + sql, (arg,)))


def main():
    print(f"Median search time over {N_QUERIES} random lookups (ms). Includes the full db.search() call.\n")
    print(f"{'orders':>9} {'indexes':>8} {'phone':>8} {'order_id':>9} {'awb':>8}")
    for n in (1_000, 100_000):
        for indexed in (True, False):
            conn, phones, n_ = make_db(n, indexed)
            t = time_searches(conn, phones, n_)
            print(f"{n:>9,} {'yes' if indexed else 'NO':>8} {t['phone']:>8.3f} {t['order_id']:>9.3f} {t['awb']:>8.3f}")
            if n == 100_000:
                p = plan(conn, "SELECT * FROM orders WHERE customer_phone = ? ORDER BY created_at DESC", phones[0])
                a = plan(conn, "SELECT * FROM orders WHERE awb = ?", "DL1000000")
                print(f"{'':>19}query plan, phone: {p}")
                print(f"{'':>19}query plan, awb:   {a}")
            conn.close()


if __name__ == "__main__":
    main()
