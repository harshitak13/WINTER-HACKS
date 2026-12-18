"""HTTP API (payload v2) helpers: decorator, errors, request parsing, owner checks."""
from __future__ import annotations

import base64
import functools
import json
import os
import traceback
from decimal import Decimal
from typing import Any, Callable

_HEADERS = {
    "Content-Type": "application/json",
    # The HTTP API's CorsConfiguration handles preflight; these keep direct
    # Lambda URLs / local tests friendly too.
    "Access-Control-Allow-Origin": "*",
    "Access-Control-Allow-Headers": "authorization, content-type",
}


class HttpError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


def _json_default(o: Any):
    if isinstance(o, Decimal):
        return int(o) if o == o.to_integral_value() else float(o)
    if isinstance(o, set):
        return list(o)
    raise TypeError(f"not JSON serializable: {type(o).__name__}")


def ok(body: dict | list, status: int = 200) -> dict:
    return {"statusCode": status, "headers": dict(_HEADERS), "body": json.dumps(body, default=_json_default, ensure_ascii=False)}


def _error(status: int, message: str) -> dict:
    return ok({"error": message}, status)


def handler(fn: Callable) -> Callable:
    """Wrap a Lambda handler: HttpError -> JSON error with its status, anything else -> 500."""
    @functools.wraps(fn)
    def wrapper(event, context=None):
        try:
            result = fn(event, context)
            if isinstance(result, dict) and "statusCode" in result:
                return result
            return ok(result if result is not None else {"ok": True})
        except HttpError as exc:
            return _error(exc.status, exc.message)
        except Exception as exc:  # noqa: BLE001
            print(json.dumps({
                "level": "error",
                "route": (event or {}).get("routeKey"),
                "error": str(exc),
                "trace": traceback.format_exc()[-2000:],
            }))
            return _error(500, "internal error")
    return wrapper


def body(event) -> dict:
    raw = (event or {}).get("body")
    if raw in (None, ""):
        return {}
    if event.get("isBase64Encoded"):
        raw = base64.b64decode(raw).decode("utf-8")
    try:
        data = json.loads(raw)
    except (TypeError, ValueError) as exc:
        raise HttpError(400, "body must be JSON") from exc
    if not isinstance(data, dict):
        raise HttpError(400, "body must be a JSON object")
    return data


def path(event, name: str) -> str:
    value = ((event or {}).get("pathParameters") or {}).get(name)
    if not value:
        raise HttpError(400, f"missing path parameter {name}")
    return value


def query(event, name: str, default=None) -> str | None:
    return ((event or {}).get("queryStringParameters") or {}).get(name, default)


def user_sub(event) -> str:
    try:
        sub = event["requestContext"]["authorizer"]["jwt"]["claims"]["sub"]
    except (KeyError, TypeError):
        sub = None
    if not sub:
        raise HttpError(401, "not signed in")
    return sub


def require_owner(event, e: str) -> dict:
    """Load event `e`; 404 if missing, 403 if the caller is not its owner. Returns the Event."""
    from kb import db  # local import keeps http.py usable without AWS in pure tests

    sub = user_sub(event)
    ev = db.get_event(e)
    if ev is None:
        raise HttpError(404, "event not found")
    if ev.get("ownerSub") != sub:
        raise HttpError(403, "not your event")
    return ev


def client_ip(event) -> str:
    return (((event or {}).get("requestContext") or {}).get("http") or {}).get("sourceIp") or "unknown"


def stage() -> str:
    return os.environ.get("STAGE", "dev")
