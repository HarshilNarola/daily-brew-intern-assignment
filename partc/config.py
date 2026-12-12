"""Shared settings for the Part C support tool."""
import datetime as dt
import os
from pathlib import Path

HERE = Path(__file__).parent
DATA_DIR = HERE / "data"
ORDERS_CSV = DATA_DIR / "orders.csv"
TICKETS_CSV = DATA_DIR / "tickets.csv"
DB_PATH = HERE / "wismo.db"

# "Today" for the tool. The sample data is from late Nov 2026, so we pin the clock
# instead of using the real date: otherwise every in-transit order slowly turns
# "stuck" as real time passes. Override with PARTC_AS_OF=2026-12-01T09:00:00.
AS_OF = dt.datetime.fromisoformat(os.getenv("PARTC_AS_OF", "2026-11-27T10:00:00"))

STUCK_AFTER_DAYS = 7  # "shipped more than 7 days ago and still not delivered"


def stuck_cutoff(as_of=None):
    """Orders shipped before this moment and still 'shipped' are stuck."""
    return (as_of or AS_OF) - dt.timedelta(days=STUCK_AFTER_DAYS)


def is_stuck(order, as_of=None):
    """The ONE definition of 'stuck', used by the Flags page, badges and replies alike."""
    # AI MISTAKE: replies counted whole days but the Flags page used exact time, so DB10660 was
    # flagged as stuck while its reply said "on its way". FIX: both now use this one function.
    return (order["status"] == "shipped" and bool(order.get("shipped_at"))
            and dt.datetime.fromisoformat(order["shipped_at"]) < stuck_cutoff(as_of))
