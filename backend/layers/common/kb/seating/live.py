"""Changing seats on the night: shared by fixes, standby offers and the plan API (Person C)."""
from __future__ import annotations

import json
import os
import time
from datetime import datetime
from zoneinfo import ZoneInfo

from botocore.exceptions import ClientError

from kb import clients, db, scoring, weather
from kb.http import HttpError

IST = ZoneInfo("Asia/Kolkata")
SOLVING_FOR_AT_MOST = 180       # seconds; after this a "solving" plan is considered dead


def now_iso() -> str:
    return datetime.now(IST).isoformat(timespec="seconds")


def is_demo(event: dict) -> bool:
    return bool(event.get("demoMode")) or os.environ.get("DEMO_MODE") == "true"


# ---------- tonight's scores ----------
def current_hour() -> int:
    """The scores hour for right now: 18..26 (before 6 PM counts as 6 PM, after 2 AM as 2 AM)."""
    h = datetime.now(IST).hour
    return min(26, h + 24) if h < 6 else max(18, h)


def current_scores(event: dict) -> dict:
    hour = current_hour()
    scores = db.get_scores(event["id"], hour)
    if scores is None:
        loc = event["venue"]["location"]
        scores = scoring.compute(event["venue"], weather.hourly(loc["lat"], loc["lng"], event["date"]), hour)
    return scores


# ---------- conditional writes ----------
def change_state(pk: str, sk: str, field: str, old: str, new: str, **fields) -> bool:
    """Set `field` from `old` to `new`. False if somebody else got there first."""
    values = {field: new, **fields}
    names = {f"#f{i}": k for i, k in enumerate(values)}
    try:
        clients.table().update_item(
            Key={"PK": pk, "SK": sk},
            UpdateExpression="SET " + ", ".join(f"#f{i} = :v{i}" for i in range(len(values))),
            ConditionExpression="#f0 = :old", ExpressionAttributeNames=names,
            ExpressionAttributeValues=db.to_dynamo({":old": old, **{f":v{i}": v for i, v in enumerate(values.values())}}))
        return True
    except ClientError as exc:
        if exc.response["Error"]["Code"] == "ConditionalCheckFailedException":
            return False
        raise


# ---------- moving people ----------
def current_plan(event: dict) -> dict | None:
    """The plan in force (a newer one may still be solving)."""
    version = event.get("planVersion") or 0
    return db.get_plan(event["id"], version) if version else None


def move_guests(event: dict, moves: dict[str, str], reason: str) -> None:
    """Give guests a new table, on the guest and in the plan in force."""
    for g, t in moves.items():
        db.update_guest(event["id"], g, tableId=t)
    if not event.get("planVersion") or not moves:
        return
    names, values = {"#a": "assign", "#r": "reasons", "#x": "explanations"}, {":why": [reason]}
    sets, old = [], []
    for i, (g, t) in enumerate(moves.items()):
        names[f"#g{i}"], values[f":t{i}"] = g, t
        sets += [f"#a.#g{i} = :t{i}", f"#r.#g{i} = :why"]
        old.append(f"#x.#g{i}")     # the old explanation is about the old table
    clients.table().update_item(
        Key={"PK": f"EVENT#{event['id']}", "SK": f"PLAN#{int(event['planVersion']):04d}"},
        UpdateExpression=f"SET {', '.join(sets)} REMOVE {', '.join(old)}",
        ExpressionAttributeNames=names, ExpressionAttributeValues=values)


def notify(guest: dict | None, kind: str, **kw) -> bool:
    """Person D's kb.notify when it is deployed. A message that fails never blocks a seat change."""
    if not guest:
        return False
    try:
        from kb import notify as messages
        return bool(messages.notify_guest(guest, kind, **kw))
    except Exception as exc:  # noqa: BLE001 - includes ImportError until D's module is merged
        print(json.dumps({"level": "warn", "msg": "guest not notified", "eventId": guest.get("eventId"),
                          "guestId": guest.get("id"), "kind": kind, "error": str(exc)[:200]}))
        return False


# ---------- starting a plan ----------
def check_idle(e: str) -> None:
    """Two solves at once would fight over the same guests."""
    plan = db.get_plan(e)
    if plan and plan.get("status") == "solving":
        age = datetime.now(IST) - datetime.fromisoformat(plan["createdAt"])
        if age.total_seconds() < SOLVING_FOR_AT_MOST:
            raise HttpError(409, "a plan is already being made, try again in a minute")


def start_plan(e: str, mode: str, reason: str | None = None, move_guest: dict | None = None) -> dict:
    """Start PlanSeating or Replan -> {executionArn, planVersion}.

    move_guest {guestId, avoidTables}: a re-plan that must give this guest (and the family at
    their table) another table, even if they have already arrived.
    """
    version = db.next_plan_version(e)
    placeholder = {
        "version": version, "status": "solving", "mode": mode, "relaxed": False, "assign": {}, "moved": [],
        "metrics": {"knowsNobody": 0, "warmSeatsToPriorityPct": 0, "feudsSeparated": 0, "solveSeconds": 0,
                    "objective": 0},
        "reasons": {}, "explanations": {}, "createdAt": now_iso(),
    }
    db.put_plan(e, placeholder)
    payload = {"eventId": e, "planVersion": version, "mode": mode}
    if reason:
        payload["reason"] = reason
    if move_guest:
        payload["moveGuest"] = move_guest
    try:
        arn = clients.sfn().start_execution(
            stateMachineArn=os.environ["PLAN_SM_ARN" if mode == "full" else "REPLAN_SM_ARN"],
            name=f"{e}-v{version}-{int(time.time())}", input=json.dumps(payload))["executionArn"]
    except Exception:
        db.put_plan(e, {**placeholder, "status": "failed", "error": "could not start planning"})
        raise
    print(json.dumps({"msg": "plan started", "eventId": e, "planVersion": version, "mode": mode, "reason": reason}))
    return {"executionArn": arn, "planVersion": version}
