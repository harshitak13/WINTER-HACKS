"""All DynamoDB access goes through here (single table, contract Section 8).

Callers always use plain float/int; this module converts to/from Decimal.

* Typed getters (get_event, list_guests, get_plan, …) return the item WITHOUT
  the internal keys PK, SK, GSI1PK, GSI1SK, ttl.
* Generic helpers (get_item, query_prefix, query_gsi1, update_item) return the
  raw item, keys included, because callers sometimes need SK (e.g. "FB#T01#…").
"""
from __future__ import annotations

import re
import time
from decimal import Decimal
from typing import Any

from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError

from kb import clients

INTERNAL_KEYS = ("PK", "SK", "GSI1PK", "GSI1SK", "ttl")


# ---------- Decimal <-> float ----------
def to_dynamo(value: Any) -> Any:
    """Recursively turn floats into Decimal (DynamoDB rejects float)."""
    if isinstance(value, bool) or value is None:
        return value
    if isinstance(value, float):
        if value != value or value in (float("inf"), float("-inf")):
            raise ValueError("DynamoDB cannot store NaN/Infinity")
        return Decimal(str(value))
    if isinstance(value, dict):
        return {k: to_dynamo(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [to_dynamo(v) for v in value]
    return value


def from_dynamo(value: Any) -> Any:
    """Recursively turn Decimal into int (if whole) or float."""
    if isinstance(value, Decimal):
        return int(value) if value == value.to_integral_value() else float(value)
    if isinstance(value, dict):
        return {k: from_dynamo(v) for k, v in value.items()}
    if isinstance(value, list):
        return [from_dynamo(v) for v in value]
    if isinstance(value, set):
        return [from_dynamo(v) for v in value]
    return value


def _clean(item: dict | None) -> dict | None:
    if item is None:
        return None
    return {k: v for k, v in from_dynamo(item).items() if k not in INTERNAL_KEYS}


def _query_all(**kwargs) -> list[dict]:
    items: list[dict] = []
    tbl = clients.table()
    while True:
        resp = tbl.query(**kwargs)
        items.extend(resp.get("Items", []))
        last = resp.get("LastEvaluatedKey")
        if not last or ("Limit" in kwargs and len(items) >= kwargs["Limit"]):
            return items
        kwargs["ExclusiveStartKey"] = last


def _event_pk(e: str) -> str:
    return f"EVENT#{e}"


def _update_expression(fields: dict) -> tuple[str, dict, dict]:
    """SET #f0 = :v0, … with names for every field (avoids reserved words like status/state)."""
    names, values, parts = {}, {}, []
    for i, (k, v) in enumerate(fields.items()):
        names[f"#f{i}"] = k
        values[f":v{i}"] = to_dynamo(v)
        parts.append(f"#f{i} = :v{i}")
    return "SET " + ", ".join(parts), names, values


# ---------- Generic ----------
def put_item(pk: str, sk: str, data: dict, ttl_seconds: int | None = None,
             gsi1: tuple[str, str] | None = None) -> None:
    item = dict(data)
    item.update(PK=pk, SK=sk)
    if ttl_seconds is not None:
        item["ttl"] = int(time.time()) + int(ttl_seconds)
    if gsi1 is not None:
        item["GSI1PK"], item["GSI1SK"] = gsi1
    clients.table().put_item(Item=to_dynamo(item))


def put_item_if_absent(pk: str, sk: str, data: dict, ttl_seconds: int | None = None) -> bool:
    """Write only if no item with this PK/SK exists. Returns False if it already exists."""
    item = dict(data)
    item.update(PK=pk, SK=sk)
    if ttl_seconds is not None:
        item["ttl"] = int(time.time()) + int(ttl_seconds)
    try:
        clients.table().put_item(Item=to_dynamo(item), ConditionExpression="attribute_not_exists(PK)")
        return True
    except ClientError as exc:
        if exc.response["Error"]["Code"] == "ConditionalCheckFailedException":
            return False
        raise


def get_item(pk: str, sk: str) -> dict | None:
    item = clients.table().get_item(Key={"PK": pk, "SK": sk}).get("Item")
    return from_dynamo(item) if item else None


def delete_item(pk: str, sk: str) -> None:
    clients.table().delete_item(Key={"PK": pk, "SK": sk})


def query_prefix(pk: str, sk_prefix: str) -> list[dict]:
    items = _query_all(KeyConditionExpression=Key("PK").eq(pk) & Key("SK").begins_with(sk_prefix))
    return [from_dynamo(i) for i in items]


def delete_prefix(pk: str, sk_prefix: str) -> int:
    """Delete every item whose SK starts with sk_prefix. Returns how many were deleted."""
    items = _query_all(
        KeyConditionExpression=Key("PK").eq(pk) & Key("SK").begins_with(sk_prefix),
        ProjectionExpression="PK, SK",
    )
    with clients.table().batch_writer() as bw:
        for i in items:
            bw.delete_item(Key={"PK": i["PK"], "SK": i["SK"]})
    return len(items)


def query_gsi1(gsi1pk: str) -> list[dict]:
    items = _query_all(IndexName="GSI1", KeyConditionExpression=Key("GSI1PK").eq(gsi1pk))
    return [from_dynamo(i) for i in items]


_COND_CONSTANTS = {":null": None, ":true": True, ":false": False, ":zero": 0}


def update_item(pk: str, sk: str, condition: str | None = None, **fields) -> dict | None:
    """SET the given fields and return the full new item, or None if `condition` failed.

    `condition` is a DynamoDB ConditionExpression. Inside it, write attribute names
    as #name (e.g. "#state = :null OR attribute_not_exists(#acceptedBy)"); the
    constants :null, :true, :false and :zero are available. Each #name is mapped
    to the attribute of the same name automatically.
    """
    if not fields:
        raise ValueError("update_item needs at least one field")
    expr, names, values = _update_expression(fields)
    kwargs: dict[str, Any] = {
        "Key": {"PK": pk, "SK": sk},
        "UpdateExpression": expr,
        "ExpressionAttributeNames": names,
        "ExpressionAttributeValues": values,
        "ReturnValues": "ALL_NEW",
    }
    if condition:
        for name in set(re.findall(r"#([A-Za-z_][A-Za-z0-9_]*)", condition)):
            names[f"#{name}"] = name
        for const, val in _COND_CONSTANTS.items():
            if re.search(re.escape(const) + r"\b", condition):
                values[const] = val
        kwargs["ConditionExpression"] = condition
    try:
        resp = clients.table().update_item(**kwargs)
    except ClientError as exc:
        if exc.response["Error"]["Code"] == "ConditionalCheckFailedException":
            return None
        raise
    return from_dynamo(resp["Attributes"])


# ---------- Events ----------
def get_event(e: str) -> dict | None:
    return _clean(clients.table().get_item(Key={"PK": _event_pk(e), "SK": "META"}).get("Item"))


def put_event(event: dict) -> None:
    """Full put of the Event item (keeps planVersionCounter if it is in `event`)."""
    put_item(_event_pk(event["id"]), "META", event,
             gsi1=(f"OWNER#{event['ownerSub']}", f"EVENT#{event['id']}"))


def list_events_for_owner(sub: str) -> list[dict]:
    events = [_clean(i) for i in query_gsi1(f"OWNER#{sub}") if i.get("SK") == "META"]
    return sorted(events, key=lambda ev: ev.get("createdAt", ""), reverse=True)


def update_event(e: str, **fields) -> dict:
    item = update_item(_event_pk(e), "META", condition="attribute_exists(PK)", **fields)
    if item is None:
        raise KeyError(f"event {e} not found")
    return _clean(item)


def incr_event(e: str, field: str, by: int = 1) -> int:
    resp = clients.table().update_item(
        Key={"PK": _event_pk(e), "SK": "META"},
        UpdateExpression="ADD #f :by",
        ExpressionAttributeNames={"#f": field},
        ExpressionAttributeValues={":by": by},
        ReturnValues="UPDATED_NEW",
    )
    return int(resp["Attributes"][field])


def next_plan_version(e: str) -> int:
    """Atomic counter on the event META item: 1, 2, 3, …"""
    return incr_event(e, "planVersionCounter", 1)


# ---------- Guests ----------
def list_guests(e: str) -> list[dict]:
    items = _query_all(KeyConditionExpression=Key("PK").eq(_event_pk(e)) & Key("SK").begins_with("GUEST#"))
    return [_clean(i) for i in items]


def get_guest(e: str, g: str) -> dict | None:
    return _clean(clients.table().get_item(Key={"PK": _event_pk(e), "SK": f"GUEST#{g}"}).get("Item"))


def get_guest_by_token(token: str) -> dict | None:
    for item in query_gsi1(f"TOKEN#{token}"):
        if item.get("GSI1SK") == "GUEST":
            return _clean(item)
    return None


def put_guests(guests: list[dict]) -> None:
    with clients.table().batch_writer(overwrite_by_pkeys=["PK", "SK"]) as bw:
        for g in guests:
            item = dict(g)
            item.update(
                PK=_event_pk(g["eventId"]), SK=f"GUEST#{g['id']}",
                GSI1PK=f"TOKEN#{g['token']}", GSI1SK="GUEST",
            )
            bw.put_item(Item=to_dynamo(item))


def update_guest(e: str, g: str, **fields) -> dict:
    item = update_item(_event_pk(e), f"GUEST#{g}", condition="attribute_exists(PK)", **fields)
    if item is None:
        raise KeyError(f"guest {g} not found in event {e}")
    return _clean(item)


def delete_guest(e: str, g: str) -> None:
    delete_item(_event_pk(e), f"GUEST#{g}")


# ---------- Rules ----------
def get_rules(e: str) -> list[dict]:
    item = get_item(_event_pk(e), "RULES")
    return (item or {}).get("rules", [])


def put_rules(e: str, rules: list[dict]) -> None:
    put_item(_event_pk(e), "RULES", {"rules": rules})


# ---------- Scores ----------
def get_scores(e: str, hour: int) -> dict | None:
    return _clean(clients.table().get_item(Key={"PK": _event_pk(e), "SK": f"SCORE#H{int(hour)}"}).get("Item"))


def put_scores(e: str, scores: dict) -> None:
    put_item(_event_pk(e), f"SCORE#H{int(scores['hour'])}", scores)


def delete_scores(e: str) -> int:
    """Invalidate every cached SCORE#H* item for the event."""
    return delete_prefix(_event_pk(e), "SCORE#H")


# ---------- Plans ----------
def get_plan(e: str, version: int | None = None) -> dict | None:
    if version is not None:
        return _clean(clients.table().get_item(
            Key={"PK": _event_pk(e), "SK": f"PLAN#{int(version):04d}"}).get("Item"))
    resp = clients.table().query(
        KeyConditionExpression=Key("PK").eq(_event_pk(e)) & Key("SK").begins_with("PLAN#"),
        ScanIndexForward=False, Limit=1,
    )
    items = resp.get("Items", [])
    return _clean(items[0]) if items else None


def put_plan(e: str, plan: dict) -> None:
    put_item(_event_pk(e), f"PLAN#{int(plan['version']):04d}", plan)
