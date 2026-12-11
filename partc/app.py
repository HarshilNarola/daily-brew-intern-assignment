"""'Where is my order?' internal support tool.

Run from the repo root:   python partc/app.py     then open http://127.0.0.1:5000
First run generates the CSVs (if missing) and builds partc/wismo.db from them.
To start fresh (e.g. after testing 'Send'), delete partc/wismo.db or run with --reset.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from flask import Flask, flash, redirect, render_template, request, url_for  # noqa: E402

import db  # noqa: E402
import replies  # noqa: E402
from config import AS_OF, DB_PATH, ORDERS_CSV, STUCK_AFTER_DAYS, TICKETS_CSV  # noqa: E402


def get_conn(reset=False):
    if not ORDERS_CSV.exists() or not TICKETS_CSV.exists():
        import generate_data
        generate_data.main()
    if reset and DB_PATH.exists():
        DB_PATH.unlink()
    fresh = not DB_PATH.exists()
    conn = db.connect(DB_PATH)
    if fresh:
        db.build(conn, ORDERS_CSV, TICKETS_CSV)
    return conn


def create_app(conn):
    app = Flask(__name__)
    app.secret_key = "local-dev-only"  # only used for flash messages

    @app.context_processor
    def globals_():
        return {"as_of": AS_OF, "stuck_days": STUCK_AFTER_DAYS,
                "nav_counts": {"tickets": len(db.open_tickets(conn)),
                               "flags": len(db.stuck_orders(conn)) + len(db.repeat_ticket_customers(conn))}}

    @app.route("/")
    def search():
        q = request.args.get("q", "")
        result = db.search(conn, q) if q.strip() else None
        return render_template("search.html", q=q, result=result, stuck_ids=db.stuck_order_ids(conn))

    @app.route("/tickets")
    def tickets():
        cards = []
        for t in db.open_tickets(conn):
            order = db.latest_order(conn, t["customer_phone"])
            text, notes = replies.suggest(t, order)
            cards.append({"ticket": t, "order": order, "suggestion": text, "notes": notes})
        return render_template("tickets.html", cards=cards, stuck_ids=db.stuck_order_ids(conn))

    @app.post("/tickets/<ticket_id>/send")
    def send(ticket_id):
        try:
            edited = db.send_reply(conn, ticket_id, request.form.get("reply", ""),
                                   request.form.get("suggested", ""), request.form.get("order_id") or None,
                                   close_others=request.form.get("close_others") == "1")
        except (ValueError, KeyError) as e:
            flash(f"Not sent: {e}", "error")
        else:
            flash(f"{ticket_id} sent and closed ({'edited by you' if edited else 'suggestion sent as-is'}).", "ok")
        return redirect(url_for("tickets"))

    @app.route("/flags")
    def flags():
        return render_template("flags.html", stuck=db.stuck_orders(conn),
                               repeat=db.repeat_ticket_customers(conn))

    return app


if __name__ == "__main__":
    app = create_app(get_conn(reset="--reset" in sys.argv))
    app.run(debug=False, port=5000)
