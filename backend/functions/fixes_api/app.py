"""Live alerts, standby offers and seat swaps (Person C).

GET  /events/{e}/alerts                              -> { alerts }          coordinator
POST /events/{e}/alerts/{tableId}/apply  { fixId }   -> { ok, swap?, executionArn? }
POST /offers/{o}/accept                  { token }   -> { ok, tableId } or 409   guest
POST /swaps/{s}/reply                    { token, yes } -> { state }             guest
"""
from __future__ import annotations

from kb import db
from kb.http import HttpError, body, handler, path, require_owner
from kb.seating.fixes import apply_fix, reply_swap
from kb.seating.standby import accept_offer


def list_alerts(event) -> dict:
    e = path(event, "e")
    require_owner(event, e)
    alerts = [{k: v for k, v in a.items() if k not in db.INTERNAL_KEYS} for a in db.query_prefix(f"EVENT#{e}", "ALERT#")]
    return {"alerts": sorted(alerts, key=lambda a: a.get("updatedAt", ""), reverse=True)}


def apply(event) -> dict:
    e, table_id = path(event, "e"), path(event, "tableId")
    require_owner(event, e)
    alert = db.get_item(f"EVENT#{e}", f"ALERT#{table_id}")
    if alert is None:
        raise HttpError(404, "no alert for this table")
    if alert.get("status") != "open":
        raise HttpError(409, "this alert has already been handled")
    fix = next((f for f in alert.get("fixes") or [] if f["id"] == body(event).get("fixId")), None)
    if fix is None:
        raise HttpError(409, "this suggestion has changed, pick one from the updated list")
    return apply_fix(e, table_id, fix)


def _token(data: dict) -> str:
    token = data.get("token")
    if not isinstance(token, str) or not token:
        raise HttpError(400, "token is required")
    return token


def accept(event) -> dict:
    won, table_id = accept_offer(path(event, "o"), _token(body(event)))
    if not won:
        raise HttpError(409, "Seat already taken")
    return {"ok": True, "tableId": table_id}


def reply(event) -> dict:
    data = body(event)
    token = _token(data)
    if not isinstance(data.get("yes"), bool):
        raise HttpError(400, "yes must be true or false")
    return {"state": reply_swap(path(event, "s"), token, data["yes"])}


ROUTES = {
    "GET /events/{e}/alerts": list_alerts,
    "POST /events/{e}/alerts/{tableId}/apply": apply,
    "POST /offers/{o}/accept": accept,
    "POST /swaps/{s}/reply": reply,
}


@handler
def lambda_handler(event, context):
    route = ROUTES.get(event["routeKey"])
    if route is None:
        raise HttpError(404, "not found")
    return route(event)
