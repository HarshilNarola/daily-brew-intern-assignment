"""Suggested replies for open tickets, based on the customer's latest order.

Template-based on purpose (no LLM): every fact in a reply comes straight from the
order row, so it can't invent a delivery date. Support edits it before sending.
Each suggestion also returns private notes for the agent (never sent to the customer).
"""
import datetime as dt
import re

from config import AS_OF, is_stuck

REFUND_WORDS = re.compile(r"refund|money back|paise|wapas|cancel", re.I)
NOT_RECEIVED_WORDS = re.compile(r"not received|didn'?t get|never got|not get|nahi aaya|nahi mila", re.I)


def _date(iso):
    return dt.datetime.fromisoformat(iso).strftime("%d %b") if iso else "?"


def _first_name(name):
    return (name or "there").split()[0]


def suggest(ticket, order, as_of=AS_OF):
    """Return (reply_text, agent_notes)."""
    msg = ticket.get("message") or ""
    wants_refund = bool(REFUND_WORDS.search(msg))
    notes = []

    if order is None:
        return ("Hi! Thanks for reaching out. We couldn't find an order linked to this phone number. "
                "Could you share your order ID (it starts with DB) or the phone number used at checkout? "
                "We'll check it right away.",
                notes + ["No order found for this phone: the customer may have ordered with another number."])

    hi = f"Hi {_first_name(order['customer_name'])},"
    oid, items = order["order_id"], order["items"]
    status = order["status"]

    # Cancel/refund requests follow the KB rule (kb-015): free cancellation before shipping;
    # after shipping it can't be cancelled, but the customer can refuse delivery.
    if wants_refund and status == "packed":
        text = (f"{hi} no problem. Your order {oid} ({items}) hasn't shipped yet, so we can cancel it free "
                f"of charge. Your refund of ₹{order['total']} will reach your original payment method in "
                f"5–7 business days.")
        notes.append("Cancel the order in the system BEFORE sending this, so it doesn't ship.")
    elif wants_refund and status == "shipped" and not is_stuck(order, as_of):
        text = (f"{hi} sorry for the trouble. Your order {oid} has already shipped with {order['courier']} "
                f"(AWB {order['awb']}), so we can't cancel it any more. If you no longer want it, simply "
                f"refuse the parcel at delivery: once it's back with us, your refund of ₹{order['total']} "
                f"takes 5–7 business days.")
        notes.append("Customer wants to cancel a shipped order: refusal at delivery is the only route (kb-015).")
    elif status == "packed":
        text = (f"{hi} thanks for your patience! Your order {oid} ({items}) is packed and will be handed "
                f"to our courier partner shortly. Orders ship within 1–2 business days, and we'll send "
                f"your tracking number as soon as it ships.")

    elif status == "shipped":
        days = (as_of - dt.datetime.fromisoformat(order["shipped_at"])).days
        if is_stuck(order, as_of):
            text = (f"{hi} we're really sorry. Your order {oid} shipped on {_date(order['shipped_at'])} with "
                    f"{order['courier']} (AWB {order['awb']}) and is taking longer than it should. We've raised "
                    f"it with {order['courier']} and will update you within 24 hours. If it can't be traced, "
                    f"we'll send a free replacement or a full refund, whichever you prefer.")
            notes.append(f"STUCK: shipped {days} days ago, not delivered. Raise an escalation with "
                         f"{order['courier']} before sending.")
        else:
            text = (f"{hi} your order {oid} is on its way. It shipped on "
                    f"{_date(order['shipped_at'])} with {order['courier']}, tracking number (AWB) "
                    f"{order['awb']}. Delivery usually takes 3–7 business days depending on your pin code.")

    elif status == "delivered":
        if NOT_RECEIVED_WORDS.search(msg):
            text = (f"{hi} sorry to hear that. Our courier {order['courier']} marked order {oid} as delivered on "
                    f"{_date(order['delivered_at'])}. Could you please check with family, neighbours or your "
                    f"building security? If it still doesn't turn up, reply here and we'll open an investigation "
                    f"with {order['courier']} (AWB {order['awb']}) right away.")
            notes.append("Customer disputes delivery: if they reply again, open a courier investigation.")
        else:
            text = (f"{hi} our records show your order {oid} ({items}) was delivered on "
                    f"{_date(order['delivered_at'])}. If anything is missing or damaged, just reply with a "
                    f"photo within 48 hours of delivery and we'll sort it out.")
            if wants_refund:
                notes.append("Refund asked on a delivered order: opened food items can't be returned (kb-016); "
                             "only damaged/leaking/expired items within 48 h qualify.")

    elif status == "returned":
        # e.g. T502: customer says "never got my coffee", our system says it came back to us.
        text = (f"{hi} we're sorry your order {oid} ({items}) didn't reach you. Our courier "
                f"{order['courier']} couldn't complete the delivery and returned it to us. We can either "
                f"re-ship it to you at no extra cost, or refund you in full (refunds take 5–7 business days "
                f"to reach your original payment method). Which would you prefer?")
        notes.append("Returned to origin: check the courier's return reason (address issue? customer "
                     "unavailable?) before re-shipping.")
    else:
        text = f"{hi} thanks for reaching out about order {oid}. Let us check and get back to you shortly."
        notes.append(f"Unknown status '{status}': check manually.")

    stuck = any(n.startswith("STUCK") for n in notes)
    if wants_refund and (status == "returned" or stuck):
        # These replies offer "re-ship or refund": wait for the customer's choice.
        notes.append("Customer asked for a refund: confirm which option they choose before processing.")
    if ticket.get("open_count", 1) > 1:
        notes.append(f"Customer has {ticket['open_count']} open tickets: reply to all of them together.")
    return text, notes
