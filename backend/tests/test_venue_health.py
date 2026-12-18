import json


def test_health(load_app, make_api_event):
    app = load_app("health")
    resp = app.lambda_handler(make_api_event("GET /health", sub=None), None)
    assert resp["statusCode"] == 200
    assert json.loads(resp["body"]) == {"ok": True, "stage": "dev"}
