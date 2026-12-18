"""GET /health (public): smoke test for deploys."""
from kb.http import handler, stage


@handler
def lambda_handler(event, context):
    return {"ok": True, "stage": stage()}
