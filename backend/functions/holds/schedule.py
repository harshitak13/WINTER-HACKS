"""PlanReady -> one EventBridge Scheduler one-time schedule per guest (Person D).

Each schedule fires 30 minutes after the guest's expected arrival and invokes HoldCheck.
Re-plans update the schedules that already exist. VIPs are skipped: their seats are never released.
"""
from __future__ import annotations

import json
import os
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

from botocore.exceptions import ClientError

from hold_common import hold_check_time
from kb import clients, db
from kb.seating.live import IST, is_demo

WORKERS = 8


def schedule_name(event_id: str, guest_id: str) -> str:
    return f"kb-{event_id}-{guest_id}"


def wants_schedule(guest: dict) -> bool:
    return (not guest.get("vipLock") and guest.get("status") == "expected" and bool(guest.get("tableId"))
            and guest.get("rsvp") != "no")


def _put_schedule(event_id: str, guest_id: str, at: datetime, enabled: bool = True) -> str:
    params = dict(
        State="ENABLED" if enabled else "DISABLED",
        Name=schedule_name(event_id, guest_id),
        GroupName=os.environ["SCHEDULE_GROUP"],
        ScheduleExpression=f"at({at.strftime('%Y-%m-%dT%H:%M:%S')})",
        ScheduleExpressionTimezone="Asia/Kolkata",
        FlexibleTimeWindow={"Mode": "OFF"},
        Target={"Arn": os.environ["HOLD_CHECK_ARN"], "RoleArn": os.environ["SCHEDULER_ROLE_ARN"],
                "Input": json.dumps({"eventId": event_id, "guestId": guest_id})},
        ActionAfterCompletion="DELETE",
    )
    try:
        clients.scheduler().create_schedule(**params)
        return "created"
    except ClientError as exc:
        if exc.response["Error"]["Code"] != "ConflictException":
            raise
    clients.scheduler().update_schedule(**params)
    return "updated"


def lambda_handler(event, context=None):
    detail = event.get("detail") or {}
    e = detail["eventId"]
    ev = db.get_event(e)
    if ev is None:
        return {"created": 0, "updated": 0, "skipped": 0, "failed": 0}
    now, demo = datetime.now(IST), is_demo(ev)
    jobs, counts = [], {"created": 0, "updated": 0, "skipped": 0, "failed": 0}
    for g in db.list_guests(e):
        try:
            at = hold_check_time(ev["date"], g.get("expectedArrival") or "")
        except ValueError:
            counts["skipped"] += 1
            continue
        if not wants_schedule(g) or (at <= now and not demo):
            counts["skipped"] += 1
            continue
        # Demo weddings are often "tonight" with times already gone. Those schedules are still made, so
        # the console shows one per guest, but switched off: the demo uses "Check late guests now",
        # and 400 holds must never start by themselves.
        jobs.append((g["id"], at, at > now))

    def run(job) -> str:
        try:
            return _put_schedule(e, *job)
        except Exception as exc:  # noqa: BLE001 - one bad schedule must not stop the other 399
            print(json.dumps({"level": "warn", "msg": "schedule not saved", "eventId": e, "guestId": job[0],
                              "error": str(exc)[:200]}))
            return "failed"

    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        for outcome in pool.map(run, jobs):
            counts[outcome] += 1
    print(json.dumps({"msg": "holds scheduled", "eventId": e, "planVersion": detail.get("planVersion"), **counts}))
    return counts
