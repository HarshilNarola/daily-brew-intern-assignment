"""SQLite layer: build the database from the CSVs, and every query the tool needs.

Why SQLite: the PDF asks whether search stays fast at 1 lakh orders. With indexes
on phone / AWB (order_id is the primary key) each lookup is an O(log n) B-tree
search instead of scanning every row. bench.py measures this.
"""
import csv
import datetime as dt
import re
import sqlite3

from config import AS_OF, stuck_cutoff as _cutoff

SCHEMA = """
CREATE TABLE orders (
    order_id       TEXT PRIMARY KEY,         -- PK = unique B-tree index: order-ID lookup
    customer_phone TEXT NOT NULL,
    customer_name  TEXT,
    created_at     TEXT NOT NULL,            -- ISO-8601 strings sort correctly as text
    status         TEXT NOT NULL CHECK (status IN ('packed','shipped','delivered','returned')),
    courier        TEXT,
    awb            TEXT,
    pincode        TEXT,
    items          TEXT,
    total          INTEGER,
    shipped_at     TEXT,
    delivered_at   TEXT
);
-- (phone, created_at): finds a customer's orders AND returns them newest-first
-- straight from the index, no separate sort step.
CREATE INDEX idx_orders_phone_created ON orders (customer_phone, created_at DESC);
CREATE UNIQUE INDEX idx_orders_awb ON orders (awb) WHERE awb IS NOT NULL;
-- stuck-shipment flag: status = 'shipped' AND shipped_at < cutoff
CREATE INDEX idx_orders_status_shipped ON orders (status, shipped_at);

CREATE TABLE tickets (
    ticket_id      TEXT PRIMARY KEY,
    customer_phone TEXT NOT NULL,
    created_at     TEXT NOT NULL,
    channel        TEXT,
    message        TEXT,
    status         TEXT NOT NULL
);
CREATE INDEX idx_tickets_status_phone ON tickets (status, customer_phone);

-- What support actually sent, and whether they edited the suggestion (audit trail).
CREATE TABLE sent_replies (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    ticket_id     TEXT NOT NULL REFERENCES tickets (ticket_id),
    order_id      TEXT,
    reply         TEXT NOT NULL,
    was_edited    INTEGER NOT NULL,
    sent_at       TEXT NOT NULL
);
"""


def connect(path):
    conn = sqlite3.connect(path, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def build(conn, orders_csv, tickets_csv):
    conn.executescript(SCHEMA)
    with open(orders_csv, encoding="utf-8") as f:
        rows = [{k: (v.strip() or None) for k, v in r.items()} for r in csv.DictReader(f)]
    for r in rows:
        r["awb"] = r["awb"].upper() if r["awb"] else None
        r["total"] = int(r["total"])
    conn.executemany("""INSERT INTO orders VALUES (:order_id, :customer_phone, :customer_name, :created_at,
                        :status, :courier, :awb, :pincode, :items, :total, :shipped_at, :delivered_at)""", rows)
    with open(tickets_csv, encoding="utf-8") as f:
        conn.executemany("""INSERT INTO tickets VALUES (:ticket_id, :customer_phone, :created_at, :channel,
                            :message, :status)""", list(csv.DictReader(f)))
    conn.commit()


# ------------------------------------------------------------------ search

def normalise_phone(text):
    """'+91 98765-00011', '098765 00011', '9876500011' -> '9876500011'."""
    digits = re.sub(r"\D", "", text)
    if len(digits) == 12 and digits.startswith("91"):
        digits = digits[2:]
    elif len(digits) == 11 and digits.startswith("0"):
        digits = digits[1:]
    return digits if len(digits) == 10 else None


def classify_query(q):
    """Decide what the agent typed: phone, order ID or AWB. One search box for all three."""
    q = q.strip()
    if not q:
        return None, None
    if re.fullmatch(r"(?i)db\s*\d+", q):
        return "order_id", re.sub(r"\s", "", q).upper()
    phone = normalise_phone(q)
    if phone and not re.search(r"[A-Za-z]", q):
        return "phone", phone
    return "awb", re.sub(r"\s", "", q).upper()


def search(conn, q):
    """Return the customer's full order history (newest first) for a phone / order ID / AWB."""
    kind, value = classify_query(q)
    result = {"query": q, "kind": kind, "value": value, "matched_order_id": None, "orders": []}
    if not kind:
        return result
    phone = value
    if kind in ("order_id", "awb"):
        col = "order_id" if kind == "order_id" else "awb"
        hit = conn.execute(f"SELECT order_id, customer_phone FROM orders WHERE {col} = ?", (value,)).fetchone()
        if not hit:
            return result
        result["matched_order_id"], phone = hit["order_id"], hit["customer_phone"]
    result["orders"] = [dict(r) for r in conn.execute(
        "SELECT * FROM orders WHERE customer_phone = ? ORDER BY created_at DESC", (phone,))]
    result["phone"] = phone
    return result


# ------------------------------------------------------------------ flags

def stuck_cutoff(as_of=AS_OF):
    return _cutoff(as_of).isoformat(timespec="seconds")


def stuck_orders(conn, as_of=AS_OF):
    """Shipped more than STUCK_AFTER_DAYS ago and still not delivered."""
    rows = conn.execute("""SELECT * FROM orders WHERE status = 'shipped' AND shipped_at < ?
                           ORDER BY shipped_at""", (stuck_cutoff(as_of),)).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        d["days_since_shipped"] = (as_of - dt.datetime.fromisoformat(r["shipped_at"])).days
        out.append(d)
    return out


def stuck_order_ids(conn, as_of=AS_OF):
    return {o["order_id"] for o in stuck_orders(conn, as_of)}


def repeat_ticket_customers(conn):
    """Customers with more than 1 OPEN ticket."""
    return [dict(r) for r in conn.execute("""
        SELECT t.customer_phone, COUNT(*) AS open_tickets, MIN(t.created_at) AS first_ticket,
               GROUP_CONCAT(t.ticket_id, ', ') AS ticket_ids,
               (SELECT customer_name FROM orders o WHERE o.customer_phone = t.customer_phone LIMIT 1) AS name
        FROM tickets t WHERE t.status = 'open'
        GROUP BY t.customer_phone HAVING COUNT(*) > 1
        ORDER BY open_tickets DESC, first_ticket""")]


# ------------------------------------------------------------------ tickets

def latest_order(conn, phone):
    r = conn.execute("SELECT * FROM orders WHERE customer_phone = ? ORDER BY created_at DESC LIMIT 1",
                     (phone,)).fetchone()
    return dict(r) if r else None


def open_tickets(conn):
    """Open tickets, oldest first (longest-waiting customer at the top)."""
    rows = conn.execute("""
        SELECT t.*, (SELECT COUNT(*) FROM tickets t2
                     WHERE t2.customer_phone = t.customer_phone AND t2.status = 'open') AS open_count
        FROM tickets t WHERE t.status = 'open' ORDER BY t.created_at""").fetchall()
    return [dict(r) for r in rows]


def send_reply(conn, ticket_id, reply, suggested, order_id=None, now=None, close_others=False):
    """'Send' = record exactly what support sent, then close the ticket.
    close_others: the same customer's other open tickets are answered by this reply too."""
    reply = reply.strip()
    if not reply:
        raise ValueError("reply is empty")
    ticket = conn.execute("SELECT status, customer_phone FROM tickets WHERE ticket_id = ?", (ticket_id,)).fetchone()
    if not ticket:
        raise KeyError(ticket_id)
    if ticket["status"] != "open":
        raise ValueError(f"{ticket_id} is already {ticket['status']}")
    was_edited = int(reply.replace("\r\n", "\n") != suggested.strip().replace("\r\n", "\n"))
    conn.execute("INSERT INTO sent_replies (ticket_id, order_id, reply, was_edited, sent_at) VALUES (?,?,?,?,?)",
                 (ticket_id, order_id, reply, was_edited, (now or dt.datetime.now()).isoformat(timespec="seconds")))
    conn.execute("UPDATE tickets SET status = 'closed' WHERE ticket_id = ?", (ticket_id,))
    if close_others:
        conn.execute("UPDATE tickets SET status = 'closed' WHERE customer_phone = ? AND status = 'open'",
                     (ticket["customer_phone"],))
    conn.commit()
    return was_edited
