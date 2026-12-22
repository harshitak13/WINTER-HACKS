"""Feedback reports -> alerts with suggested fixes (Person D + Person C's fixes).

DynamoDB stream handler, filtered to new items whose SK starts with FB#. For every table in
the batch: count the last 10 minutes of reports; cold >= 3, loud >= 3 or access >= 1 opens
(or refreshes) ALERT#{table} with C's suggestions, easiest first.
"""
from __future__ import annotations

import json
from collections import Counter
from datetime import datetime, timedelta

from kb import db
from kb.seating.fixes import suggest_fixes
from kb.seating.live import IST, current_plan, current_scores, now_iso

WINDOW = timedelta(minutes=10)
THRESHOLD = {"cold": 3, "loud": 3, "access": 1}


def _parse(ts: str | None) -> datetime | None:
    try:
        return datetime.fromisoformat(ts) if ts else None
    except ValueError:
        return None


def recent_reports(event_id: str, table_id: str, since: datetime) -> list[dict]:
    """This table's reports after `since`, oldest first."""
    reports = []
    for item in db.query_prefix(f"EVENT#{event_id}", f"FB#{table_id}#"):
        at = _parse(item.get("ts"))
        if at and at > since:
            reports.append(item)
    return sorted(reports, key=lambda r: r["ts"])


def refresh_alert(event_id: str, table_id: str, now: datetime | None = None) -> dict | None:
    """Recount one table and write its alert. Returns the alert, or None when there is nothing to show."""
    now = now or datetime.now(IST)
    pk, sk = f"EVENT#{event_id}", f"ALERT#{table_id}"
    existing = db.get_item(pk, sk)
    since = now - WINDOW
    if existing and existing.get("status") == "resolved":
        # Reports from before the fix was applied are settled: only newer ones count.
        since = max(since, _parse(existing.get("updatedAt")) or since)
    reports = recent_reports(event_id, table_id, since)
    counts = {"cold": 0, "loud": 0, "access": 0, **Counter(r["type"] for r in reports if r.get("type") in THRESHOLD)}
    over = any(counts[k] >= n for k, n in THRESHOLD.items())
    if not over:
        if existing and existing.get("status") == "open":
            db.update_item(pk, sk, counts=counts)       # keep the alert, show the latest numbers
        return None
    event = db.get_event(event_id)
    if event is None:
        return None
    reporter = next((r.get("token") for r in reversed(reports) if r.get("type") == "access" and r.get("token")), None)
    fixes = suggest_fixes(event, db.list_guests(event_id), current_plan(event) or {}, current_scores(event),
                          table_id, counts, reporter_token=reporter)
    alert = {"tableId": table_id, "counts": counts, "fixes": fixes, "status": "open", "updatedAt": now_iso()}
    db.put_item(pk, sk, alert)
    print(json.dumps({"msg": "alert", "eventId": event_id, "tableId": table_id, "counts": counts,
                      "fixes": [f["id"] for f in fixes]}))
    return alert


def lambda_handler(event, context=None):
    tables = set()
    for record in event.get("Records") or []:
        keys = (record.get("dynamodb") or {}).get("Keys") or {}
        pk, sk = keys.get("PK", {}).get("S", ""), keys.get("SK", {}).get("S", "")
        if record.get("eventName") == "INSERT" and pk.startswith("EVENT#") and sk.startswith("FB#"):
            tables.add((pk.split("#", 1)[1], sk.split("#")[1]))
    opened = 0
    for event_id, table_id in sorted(tables):
        try:
            opened += refresh_alert(event_id, table_id) is not None
        except Exception as exc:  # noqa: BLE001 - one table's problem must not block the batch (it would be retried forever)
            print(json.dumps({"level": "error", "msg": "alert not refreshed", "eventId": event_id,
                              "tableId": table_id, "error": str(exc)[:300]}))
    return {"tables": len(tables), "alerts": opened}
