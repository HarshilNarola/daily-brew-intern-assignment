"""Grow the 4 given orders / 2 given tickets into ~1,000 orders and ~60 tickets.

Run:  python partc/generate_data.py   -> partc/data/orders.csv, partc/data/tickets.csv
Seeded, so every run produces the same files.

Design notes
- The given rows are kept exactly as given. We ADD two columns, shipped_at and
  delivered_at, because the "shipped more than 7 days ago" flag cannot be computed
  from created_at alone. For the 4 given rows these two values are derived by us
  (KB rule: ships in 1-2 business days); for generated rows they are generated.
- Status follows from the dates relative to AS_OF, so the data is self-consistent:
  a "delivered" order always has shipped_at < delivered_at <= AS_OF, etc.
- Edge cases are planted on purpose so every feature has something to show:
  lost-in-transit shipments, customers with 2-3 open tickets, a ticket from a phone
  with no orders, Hinglish messages, refund requests.
"""
import csv
import datetime as dt
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from config import AS_OF, DATA_DIR, ORDERS_CSV, TICKETS_CSV  # noqa: E402

random.seed(42)

ORDER_COLS = ["order_id", "customer_phone", "customer_name", "created_at", "status", "courier",
              "awb", "pincode", "items", "total", "shipped_at", "delivered_at"]
TICKET_COLS = ["ticket_id", "customer_phone", "created_at", "channel", "message", "status"]

# --- the given sample data, verbatim (+ our derived shipped_at / delivered_at) ---
GIVEN_ORDERS = [
    ["DB10231", "9876500011", "Asha R", "2026-11-20T10:12:00", "shipped", "Delhivery", "DL883201", "560034",
     "Cold Brew 6-pack x1", 540, "2026-11-21T15:00:00", ""],
    ["DB10232", "9876500022", "Rohit K", "2026-11-21T14:40:00", "delivered", "BlueDart", "BD772110", "400050",
     "Beans 250g x2", 798, "2026-11-22T12:00:00", "2026-11-25T16:30:00"],
    ["DB10233", "9876500011", "Asha R", "2026-11-25T09:05:00", "packed", "", "", "560034",
     "Instant Coffee x3", 747, "", ""],
    ["DB10234", "9876500033", "Meera S", "2026-11-18T18:22:00", "returned", "Delhivery", "DL883355", "110017",
     "Cold Brew 6-pack x1", 540, "2026-11-19T11:00:00", ""],
]
GIVEN_TICKETS = [
    ["T501", "9876500011", "2026-11-26T11:00:00", "whatsapp", "where is my order??", "open"],
    ["T502", "9876500033", "2026-11-26T12:30:00", "email", "I never got my coffee, refund please", "open"],
]

# --- realistic ingredients (prices match the Part B knowledge base) ---
PRODUCTS = [("Cold Brew 6-pack", 540, 30), ("Cold Brew bottle", 99, 12), ("Hazelnut Cold Brew", 110, 12),
            ("Beans 250g", 399, 20), ("Instant Coffee", 249, 26)]  # name, price, popularity weight
COURIERS = {"Delhivery": "DL", "BlueDart": "BD", "Ecom Express": "EE", "XpressBees": "XB", "Shadowfax": "SF"}
PINCODES = ["560034", "560076", "400050", "400076", "110017", "110085", "122002", "600020", "500081",
            "411001", "700019", "380015", "302017", "682024", "160017", "226010", "452010", "641004"]
FIRST = ["Aarav", "Vivaan", "Aditya", "Arjun", "Sai", "Ishaan", "Rohan", "Kabir", "Ananya", "Diya", "Priya",
         "Kavya", "Aditi", "Neha", "Pooja", "Riya", "Sneha", "Meera", "Rahul", "Vikram", "Karan", "Nikhil",
         "Sanjay", "Deepa", "Lakshmi", "Fatima", "Imran", "Zoya", "Harpreet", "Gurpreet", "Joseph", "Anita",
         "Suresh", "Ramesh", "Divya", "Tanvi", "Yash", "Manish", "Nisha", "Farhan"]
LAST_INITIAL = list("ABCDGHIJKLMNPRSTVY")

FREE_DELIVERY_ABOVE, DELIVERY_FEE = 499, 49  # KB: free delivery above Rs 499, else Rs 49

TICKET_MESSAGES = {
    "wismo": ["where is my order??", "Order kab aayega?", "Hi, any update on my order?",
              "Can you share tracking for my order?", "my order is still not delivered", "order status please"],
    # only used when the order really is a week+ old, so the message matches the data
    "wismo_old": ["It's been a week, where is my cold brew?", "Ordered ages ago, still nothing. Update please"],
    "angry": ["Still no delivery. Very disappointed!!", "This is the 3rd time I'm asking. Where is my order???",
              "Worst experience, nobody replies. Need my order NOW"],
    "refund": ["I want a refund, the order never came", "Paise wapas chahiye, order nahi aaya",
               "Please cancel and refund my order"],
    "delivered_missing": ["It says delivered but I didn't get anything", "Tracking shows delivered, not received"],
}


def iso(t):
    return t.strftime("%Y-%m-%dT%H:%M:%S")


def make_customers(n):
    used_phones = {r[1] for r in GIVEN_ORDERS}
    customers = []
    while len(customers) < n:
        phone = str(random.choice([6, 7, 8, 9])) + "".join(random.choices("0123456789", k=9))
        if phone in used_phones:
            continue
        used_phones.add(phone)
        name = f"{random.choice(FIRST)} {random.choice(LAST_INITIAL)}"
        customers.append((phone, name, random.choice(PINCODES)))
    return customers


def make_items():
    n_lines = random.choices([1, 2, 3], weights=[70, 24, 6])[0]
    lines = random.sample(PRODUCTS, k=n_lines)  # sample(), so no product appears twice
    parts, subtotal = [], 0
    for name, price, _ in lines:
        qty = random.choices([1, 2, 3], weights=[65, 25, 10])[0]
        parts.append(f"{name} x{qty}")
        subtotal += price * qty
    total = subtotal + (0 if subtotal > FREE_DELIVERY_ABOVE else DELIVERY_FEE)
    return "; ".join(parts), total


def make_orders(n_new):
    customers = make_customers(620)
    # A minority of loyal customers order much more often (realistic repeat buyers).
    weights = [6 if i < 60 else 1 for i in range(len(customers))]
    awbs = {r[6] for r in GIVEN_ORDERS if r[6]}
    rows = []
    for i in range(n_new):
        phone, name, pin = random.choices(customers, weights=weights)[0]
        created = AS_OF - dt.timedelta(days=random.uniform(0.05, 75))
        items, total = make_items()
        courier = random.choice(list(COURIERS))
        shipped = created + dt.timedelta(days=random.uniform(0.6, 2.5))  # ships in 1-2 business days
        transit = dt.timedelta(days=random.uniform(2.5, 7.5))  # delivery 3-7 business days
        delivered = shipped + transit
        lost = random.random() < 0.035  # lost / stuck with courier
        returned = random.random() < 0.04

        if shipped > AS_OF:
            status, shipped_s, delivered_s, courier = "packed", "", "", ""
        elif returned and AS_OF - shipped > dt.timedelta(days=6):
            status, shipped_s, delivered_s = "returned", iso(shipped), ""
        elif lost or delivered > AS_OF:
            status, shipped_s, delivered_s = "shipped", iso(shipped), ""
        else:
            status, shipped_s, delivered_s = "delivered", iso(shipped), iso(delivered)

        awb = ""
        if courier:
            while not awb or awb in awbs:
                awb = COURIERS[courier] + str(random.randint(1_000_000, 9_999_999))
            awbs.add(awb)
        rows.append([f"DB{10235 + i}", phone, name, iso(created), status, courier, awb, pin,
                     items, total, shipped_s, delivered_s])
    return rows


def make_tickets(orders):
    by_phone = {}
    for o in orders:
        by_phone.setdefault(o[1], []).append(o)
    latest = {p: max(os_, key=lambda o: o[3]) for p, os_ in by_phone.items()}
    given_phones = {t[1] for t in GIVEN_TICKETS}

    def age_days(phone, field=3):
        return (AS_OF - dt.datetime.fromisoformat(latest[phone][field])).total_seconds() / 86400

    # People write in about orders that are not delivered yet, or have a problem.
    candidates = [p for p, o in latest.items()
                  if p not in given_phones and o[4] in ("packed", "shipped", "returned")]
    # Repeat chasers: an order that has been out for a while (4+ days), so chasing makes sense.
    chasers = [p for p in candidates if latest[p][4] == "shipped" and age_days(p) >= 4]
    # "Delivered but not received" only makes sense for a recent delivery.
    delivered = [p for p, o in latest.items() if p not in given_phones and o[4] == "delivered"
                 and age_days(p, field=11) <= 7]
    for lst in (candidates, chasers, delivered):
        random.shuffle(lst)
    chasers = chasers[:6]
    candidates = [p for p in candidates if p not in chasers]

    tickets, tid = [], 503

    def add(phone, kind, status="open", at=None):
        nonlocal tid
        if at is None:  # somewhere between the order (+2 h) and now (-30 min)
            start = dt.datetime.fromisoformat(latest[phone][3]) + dt.timedelta(hours=2) if phone in latest \
                else AS_OF - dt.timedelta(days=2)
            end = AS_OF - dt.timedelta(minutes=30)
            at = start + (end - start) * random.random() if end > start else end
        if kind == "wismo" and phone in latest and (at - dt.datetime.fromisoformat(latest[phone][3])).days >= 6:
            kind = random.choice(["wismo", "wismo_old"])
        channel = random.choices(["whatsapp", "email", "instagram", "phone"], weights=[55, 25, 10, 10])[0]
        tickets.append([f"T{tid}", phone, iso(at), channel, random.choice(TICKET_MESSAGES[kind]), status])
        tid += 1

    for p in candidates[:34]:  # ordinary where-is-my-order tickets
        add(p, random.choices(["wismo", "refund"], weights=[85, 15])[0])
    for p in chasers:  # PLANTED: same customer chasing 2-3 times, a day apart, getting angrier
        n = random.choice([2, 3])
        first = AS_OF - dt.timedelta(days=n, hours=random.uniform(1, 8))
        for k in range(n):
            add(p, "wismo" if k == 0 else "angry", at=first + dt.timedelta(days=k))
    for p in delivered[:4]:  # "says delivered but not received"
        add(p, "delivered_missing")
    for p in candidates[34:44]:  # older tickets that support already closed
        add(p, "wismo", status="closed")
    add("9123400000", "wismo")  # PLANTED: phone with no orders (customer used another number)
    return GIVEN_TICKETS + sorted(tickets, key=lambda t: t[2])


def main():
    DATA_DIR.mkdir(exist_ok=True)
    orders = GIVEN_ORDERS + make_orders(996)
    tickets = make_tickets(orders)
    with open(ORDERS_CSV, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(ORDER_COLS)
        w.writerows(orders)
    with open(TICKETS_CSV, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(TICKET_COLS)
        w.writerows(tickets)
    print(f"wrote {len(orders)} orders -> {ORDERS_CSV}")
    print(f"wrote {len(tickets)} tickets -> {TICKETS_CSV}")


if __name__ == "__main__":
    main()
