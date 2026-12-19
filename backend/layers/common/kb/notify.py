"""Messages to guests (Person D).

guest_link()    the guest's own page, where every message sends them
send_email()    SES; never raises (the SES sandbox rejects unverified addresses)
notify_guest()  one short message per kind, in Hinglish or English by guest.lang

Kinds: hold_ask, offer, swap, moved, backup_seat. The guest page shows the same
question as a banner, so a guest without an email still gets asked.
"""
from __future__ import annotations

import json
import os
import re

from kb import clients

KINDS = ("hold_ask", "offer", "swap", "moved", "backup_seat")


def guest_link(token: str) -> str:
    return f"{os.environ.get('FRONTEND_URL', 'http://localhost:5173').rstrip('/')}/g/{token}"


def table_label(table_id: str | None) -> str:
    """"T03" -> "3"; anything without a number is shown as it is."""
    m = re.search(r"(\d+)", table_id or "")
    return str(int(m.group(1))) if m else (table_id or "?")


def polite_name(guest: dict) -> str:
    """"Mukesh Sharma (Sharma ji)" -> "Sharma ji"; "Kamla Devi (Dadi)" -> "Kamla ji"."""
    name = (guest.get("name") or "").strip()
    nick = re.search(r"\(([^)]+)\)", name)
    if nick and nick.group(1).strip().lower().endswith(" ji"):
        return nick.group(1).strip()
    first = re.sub(r"\([^)]*\)", "", name).split()
    return f"{first[0]} ji" if first else "Namaste"


def message(guest: dict, kind: str, **kw) -> tuple[str, str]:
    """(subject, text) for one message. Pure, so the wording can be tested."""
    if kind not in KINDS:
        raise ValueError(f"unknown message kind {kind!r}")
    hi = guest.get("lang") == "hi"
    name, link = polite_name(guest), guest_link(guest["token"])
    t = table_label(kw.get("tableId") or guest.get("tableId"))
    reason = str(kw.get("reason") or "").strip()

    if kind == "hold_ask":
        again = int(kw.get("attempt") or 1) > 1
        if hi:
            lead = "Ek baar phir pooch rahe hain: " if again else ""
            return ("Kya aap aa rahe hain?",
                    f"{name}, {lead}aapki garam seat Table {t} par taiyaar hai 🔥 Kya aap aa rahe hain? {link}")
        lead = "Asking once more: " if again else ""
        return ("Are you coming?",
                f"{name}, {lead}your warm seat at Table {t} is ready 🔥 Are you coming? {link}")
    if kind == "offer":
        if hi:
            return ("Ek garam seat khaali hui hai",
                    f"{name}, ek garam seat Table {t} par khaali hui hai, chahiye? Jo pehle haan kahe, seat unki. {link}")
        return ("A warmer seat is free",
                f"{name}, a warmer seat at Table {t} just became free. Want it? First to say yes gets it. {link}")
    if kind == "swap":
        if hi:
            return ("Kya aap seat badlenge?",
                    f"{name}, ek bujurg mehmaan ko aapki seat se aaram milega. Kya aap Table {t} par baith sakte hain? 🙏 {link}")
        return ("Would you swap seats?",
                f"{name}, an elder guest would be more comfortable in your seat. Would you move to Table {t}? 🙏 {link}")
    if kind == "moved":
        if hi:
            return ("Aapki seat badli hai",
                    f"{name}, aapki seat ab Table {t} par hai{': ' + reason if reason else ''}. {link}")
        return ("Your seat has changed",
                f"{name}, your seat is now at Table {t}{': ' + reason if reason else ''}. {link}")
    # backup_seat
    if hi:
        return ("Swagat hai!", f"Swagat hai, {name}! Aapki seat Table {t} par hai. {link}")
    return ("Welcome!", f"Welcome, {name}! Your seat is at Table {t}. {link}")


def send_email(to: str | None, subject: str, text: str) -> bool:
    """True if SES accepted it. No-op False without an address; never raises."""
    if not to:
        return False
    try:
        clients.ses().send_email(
            Source=os.environ.get("SES_FROM", "noreply@example.com"),
            Destination={"ToAddresses": [to]},
            Message={"Subject": {"Data": f"Shaadi Sorted: {subject}", "Charset": "UTF-8"},
                     "Body": {"Text": {"Data": text, "Charset": "UTF-8"}}},
        )
        return True
    except Exception as exc:  # noqa: BLE001 - sandbox rejections, throttling, missing permission
        print(json.dumps({"level": "warn", "msg": "email not sent", "error": str(exc)[:300]}))
        return False


def notify_guest(guest: dict, kind: str, **kw) -> bool:
    """Email the guest about `kind`. True if a message went out."""
    subject, text = message(guest, kind, **kw)
    sent = send_email(guest.get("email"), subject, text)
    print(json.dumps({"msg": "guest notified" if sent else "guest not emailed", "eventId": guest.get("eventId"),
                      "guestId": guest.get("id"), "kind": kind}))
    return sent
