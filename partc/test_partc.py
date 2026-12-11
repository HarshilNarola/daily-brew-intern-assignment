"""Tests for the Part C tool. Run from the repo root:  python -m unittest partc/test_partc.py -v
Each test gets a fresh in-memory database built from partc/data/*.csv.
"""
import datetime as dt
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import db  # noqa: E402
import replies  # noqa: E402
from config import AS_OF, ORDERS_CSV, TICKETS_CSV  # noqa: E402


class Base(unittest.TestCase):
    def setUp(self):
        self.conn = db.connect(":memory:")
        db.build(self.conn, ORDERS_CSV, TICKETS_CSV)

    def tearDown(self):
        self.conn.close()


class TestSearch(Base):
    def test_phone_returns_all_orders_newest_first(self):
        r = db.search(self.conn, "9876500011")  # Asha: given orders DB10231 (20 Nov) + DB10233 (25 Nov)
        self.assertEqual(r["kind"], "phone")
        self.assertEqual([o["order_id"] for o in r["orders"]], ["DB10233", "DB10231"])

    def test_phone_formats(self):
        for q in ["+91 98765 00011", "098765-00011", " 9876500011 ", "919876500011"]:
            self.assertEqual(db.search(self.conn, q)["phone"], "9876500011", q)

    def test_order_id_returns_whole_customer_history(self):
        r = db.search(self.conn, "db10231")  # lower case on purpose
        self.assertEqual(r["kind"], "order_id")
        self.assertEqual(r["matched_order_id"], "DB10231")
        self.assertEqual(len(r["orders"]), 2)  # both of Asha's orders, not just the matched one

    def test_awb_case_insensitive(self):
        r = db.search(self.conn, "dl883355")
        self.assertEqual(r["kind"], "awb")
        self.assertEqual(r["matched_order_id"], "DB10234")

    def test_not_found_and_empty(self):
        self.assertEqual(db.search(self.conn, "DB99999")["orders"], [])
        self.assertEqual(db.search(self.conn, "XX0000000")["orders"], [])
        self.assertIsNone(db.search(self.conn, "   ")["kind"])

    def test_every_customer_sorted_newest_first(self):
        phones = [r[0] for r in self.conn.execute("SELECT DISTINCT customer_phone FROM orders")]
        for p in phones:
            dates = [o["created_at"] for o in db.search(self.conn, p)["orders"]]
            self.assertEqual(dates, sorted(dates, reverse=True), p)


class TestFlags(Base):
    def test_stuck_rule(self):
        cutoff = (AS_OF - dt.timedelta(days=7)).isoformat()
        stuck = db.stuck_orders(self.conn)
        self.assertGreater(len(stuck), 0)
        for o in stuck:
            self.assertEqual(o["status"], "shipped")
            self.assertLess(o["shipped_at"], cutoff)
            self.assertIsNone(o["delivered_at"])
            self.assertGreaterEqual(o["days_since_shipped"], 7)
        # the opposite direction: every shipped-before-cutoff order IS flagged
        expected = {r[0] for r in self.conn.execute(
            "SELECT order_id FROM orders WHERE status='shipped' AND shipped_at < ?", (cutoff,))}
        self.assertEqual({o["order_id"] for o in stuck}, expected)

    def test_given_order_not_stuck_yet(self):
        # DB10231 shipped 21 Nov 15:00; as of 27 Nov 10:00 that's under 6 days.
        self.assertNotIn("DB10231", db.stuck_order_ids(self.conn))

    def test_stuck_moves_with_as_of(self):
        later = AS_OF + dt.timedelta(days=3)
        self.assertIn("DB10231", db.stuck_order_ids(self.conn, as_of=later))

    def test_delivered_and_returned_never_stuck(self):
        statuses = {self.conn.execute("SELECT status FROM orders WHERE order_id=?", (i,)).fetchone()[0]
                    for i in db.stuck_order_ids(self.conn)}
        self.assertEqual(statuses, {"shipped"})

    def test_repeat_ticket_customers(self):
        rep = db.repeat_ticket_customers(self.conn)
        self.assertGreater(len(rep), 0)
        for c in rep:
            n = self.conn.execute("SELECT COUNT(*) FROM tickets WHERE customer_phone=? AND status='open'",
                                  (c["customer_phone"],)).fetchone()[0]
            self.assertEqual(n, c["open_tickets"])
            self.assertGreater(n, 1)

    def test_closed_tickets_dont_count(self):
        phone = db.repeat_ticket_customers(self.conn)[0]["customer_phone"]
        self.conn.execute("UPDATE tickets SET status='closed' WHERE customer_phone=?", (phone,))
        self.assertNotIn(phone, [c["customer_phone"] for c in db.repeat_ticket_customers(self.conn)])


class TestReplies(Base):
    def ticket(self, tid):
        return next(t for t in db.open_tickets(self.conn) if t["ticket_id"] == tid)

    def test_t501_uses_latest_order_packed(self):
        t = self.ticket("T501")  # Asha has a shipped AND a newer packed order
        order = db.latest_order(self.conn, t["customer_phone"])
        self.assertEqual(order["order_id"], "DB10233")
        text, _ = replies.suggest(t, order)
        self.assertIn("DB10233", text)
        self.assertIn("packed", text)

    def test_t502_returned_but_customer_says_never_got_it(self):
        t = self.ticket("T502")
        text, notes = replies.suggest(t, db.latest_order(self.conn, t["customer_phone"]))
        self.assertIn("returned", text)
        self.assertIn("refund", text)
        self.assertTrue(any("refund" in n.lower() for n in notes))

    def test_every_status_has_specific_reply(self):
        t = {"message": "where is my order?", "open_count": 1}
        for status, must in [("packed", "packed"), ("shipped", "AWB"), ("delivered", "delivered on"),
                             ("returned", "returned")]:
            o = dict(self.conn.execute("SELECT * FROM orders WHERE status=? LIMIT 1", (status,)).fetchone())
            text, _ = replies.suggest(t, o)
            self.assertIn(must, text, status)
            self.assertIn(o["order_id"], text, status)

    def test_stuck_shipment_reply_apologises_and_escalates(self):
        o = db.stuck_orders(self.conn)[0]
        text, notes = replies.suggest({"message": "where is my order", "open_count": 1}, o)
        self.assertIn("sorry", text.lower())
        self.assertTrue(any(n.startswith("STUCK") for n in notes))

    def test_reply_and_flag_agree_on_stuck(self):
        # Regression: replies used whole days (.days > 7) while the flag used exact time,
        # so an order shipped 7.5 days ago was flagged stuck but got an "on its way" reply.
        stuck_ids = db.stuck_order_ids(self.conn)
        for o in self.conn.execute("SELECT * FROM orders WHERE status='shipped'"):
            _, notes = replies.suggest({"message": "where is my order", "open_count": 1}, dict(o))
            self.assertEqual(any(n.startswith("STUCK") for n in notes), o["order_id"] in stuck_ids, o["order_id"])

    def test_cancel_requests_follow_kb_rule(self):
        t = {"message": "Please cancel and refund my order", "open_count": 1}
        packed = dict(self.conn.execute("SELECT * FROM orders WHERE status='packed' LIMIT 1").fetchone())
        text, notes = replies.suggest(t, packed)
        self.assertIn("cancel it free", text)
        self.assertTrue(any("BEFORE sending" in n for n in notes))
        stuck = db.stuck_order_ids(self.conn)
        shipped = next(dict(o) for o in self.conn.execute("SELECT * FROM orders WHERE status='shipped'")
                       if o["order_id"] not in stuck)
        text, _ = replies.suggest(t, shipped)
        self.assertIn("refuse the parcel", text)
        self.assertNotIn("on its way", text)

    def test_unknown_phone(self):
        t = next(t for t in db.open_tickets(self.conn) if db.latest_order(self.conn, t["customer_phone"]) is None)
        text, notes = replies.suggest(t, None)
        self.assertIn("order ID", text)

    def test_no_reply_has_unfilled_placeholders(self):
        for t in db.open_tickets(self.conn):
            text, _ = replies.suggest(t, db.latest_order(self.conn, t["customer_phone"]))
            self.assertNotIn("{", text)
            self.assertNotIn("None", text)


class TestSend(Base):
    def test_edited_reply_is_saved_and_ticket_closed(self):
        edited = db.send_reply(self.conn, "T501", "My own words", "Suggested words", "DB10233")
        self.assertEqual(edited, 1)
        row = self.conn.execute("SELECT * FROM sent_replies WHERE ticket_id='T501'").fetchone()
        self.assertEqual(row["reply"], "My own words")
        status = self.conn.execute("SELECT status FROM tickets WHERE ticket_id='T501'").fetchone()[0]
        self.assertEqual(status, "closed")

    def test_unedited_and_double_send(self):
        self.assertEqual(db.send_reply(self.conn, "T502", "Same\r\n", "Same\n"), 0)  # browser CRLF != edit
        with self.assertRaises(ValueError):
            db.send_reply(self.conn, "T502", "again", "again")

    def test_empty_reply_rejected(self):
        with self.assertRaises(ValueError):
            db.send_reply(self.conn, "T501", "   ", "x")

    def test_close_others(self):
        c = db.repeat_ticket_customers(self.conn)[0]
        first = c["ticket_ids"].split(", ")[0]
        db.send_reply(self.conn, first, "one reply for all", "x", close_others=True)
        left = self.conn.execute("SELECT COUNT(*) FROM tickets WHERE customer_phone=? AND status='open'",
                                 (c["customer_phone"],)).fetchone()[0]
        self.assertEqual(left, 0)


class TestWebApp(Base):
    def setUp(self):
        super().setUp()
        import app as app_module
        self.client = app_module.create_app(self.conn).test_client()

    def test_pages_render(self):
        for url in ["/", "/?q=9876500011", "/?q=DB10234", "/?q=nothing123", "/tickets", "/flags"]:
            self.assertEqual(self.client.get(url).status_code, 200, url)

    def test_search_page_shows_orders(self):
        html = self.client.get("/?q=DL883201").get_data(as_text=True)
        self.assertIn("DB10233", html)
        self.assertIn("DB10231", html)

    def test_no_python_objects_leak_into_html(self):
        # Regression: Jinja resolved {{ o.items }} to dict.items() (a method), so the page
        # showed "<built-in method items of dict object>" instead of the items text.
        for url in ["/?q=9876500011", "/tickets", "/flags"]:
            html = self.client.get(url).get_data(as_text=True)
            self.assertNotIn("built-in method", html, url)
            self.assertNotIn("object at 0x", html, url)
        self.assertIn("Instant Coffee x3", self.client.get("/?q=9876500011").get_data(as_text=True))

    def test_send_via_form(self):
        r = self.client.post("/tickets/T501/send", data={"reply": "Edited!", "suggested": "orig", "order_id": "DB10233"})
        self.assertEqual(r.status_code, 302)
        html = self.client.get("/tickets").get_data(as_text=True)
        self.assertIn("T501 sent and closed (edited by you)", html)  # flash message
        self.assertNotIn('id="T501"', html)  # the ticket card itself is gone


if __name__ == "__main__":
    unittest.main()
