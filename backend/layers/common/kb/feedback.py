"""Table feedback: 🥶 too cold / 🔊 too loud / ♿ need a chair or wheelchair space (Person D).

record_feedback() is shared by the table QR page and B's voice kiosk ("bahut thand hai").
Each report is an item FB#{table}#{time}; D's AlertsFunction reads them from the stream.
"""
from __future__ import annotations

import os
import time
from datetime import datetime
from zoneinfo import ZoneInfo

from botocore.exceptions import ClientError

from kb import clients, db

IST = ZoneInfo("Asia/Kolkata")
TYPES = ("cold", "loud", "access")
RATE_LIMIT_S, RATE_LIMIT_DEMO_S = 300, 20
KEEP_S = 1800


def rate_limit_seconds() -> int:
    return RATE_LIMIT_DEMO_S if os.environ.get("DEMO_MODE") == "true" else RATE_LIMIT_S


def _first_in_window(pk: str, sk: str, seconds: int) -> bool:
    """One report per person per table per window.

    DynamoDB deletes expired items hours late, so the write also succeeds over an item
    whose ttl has already passed.
    """
    now = int(time.time())
    try:
        clients.table().put_item(
            Item={"PK": pk, "SK": sk, "ttl": now + seconds},
            ConditionExpression="attribute_not_exists(PK) OR #ttl <= :now",
            ExpressionAttributeNames={"#ttl": "ttl"}, ExpressionAttributeValues={":now": now})
        return True
    except ClientError as exc:
        if exc.response["Error"]["Code"] == "ConditionalCheckFailedException":
            return False
        raise


def record_feedback(event_id: str, table_id: str, type: str, token: str | None, ip: str | None) -> bool:
    """Save one report. False if this person already reported this table a moment ago."""
    if type not in TYPES:
        raise ValueError(f"feedback type must be one of {', '.join(TYPES)}")
    pk = f"EVENT#{event_id}"
    if not _first_in_window(pk, f"FBRL#{token or ip or 'unknown'}#{table_id}", rate_limit_seconds()):
        return False
    ts = datetime.now(IST).isoformat()      # microseconds, so two reports never share a key
    db.put_item(pk, f"FB#{table_id}#{ts}", {"tableId": table_id, "type": type, "token": token, "ts": ts},
                ttl_seconds=KEEP_S)
    return True
