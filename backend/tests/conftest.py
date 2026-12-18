"""Shared pytest setup.

* Puts layers/common (the `kb` package) and every functions/<name>/ folder on sys.path.
* Every function's handler file is called app.py, so import handlers with the
  `load_app("venue")` fixture rather than `import app` (which would collide).
* `sample_event` loads ../data/sample_event.json (B's file) or skips if absent.
* `ddb` gives a moto-mocked DynamoDB table shaped like the real one.
"""
from __future__ import annotations

import importlib.util
import json
import os
import sys
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parent.parent
REPO = BACKEND.parent

sys.path.insert(0, str(BACKEND / "layers" / "common"))
for fn_dir in sorted((BACKEND / "functions").glob("*")):
    if fn_dir.is_dir() and str(fn_dir) not in sys.path:
        sys.path.append(str(fn_dir))

# Safe defaults so nothing ever talks to real AWS from tests.
os.environ.setdefault("AWS_DEFAULT_REGION", "ap-south-1")
os.environ.setdefault("AWS_REGION", "ap-south-1")
os.environ.setdefault("AWS_ACCESS_KEY_ID", "testing")
os.environ.setdefault("AWS_SECRET_ACCESS_KEY", "testing")
os.environ.setdefault("TABLE_NAME", "kb-test")
os.environ.setdefault("BUCKET_NAME", "kb-data-test")
os.environ.setdefault("DEMO_MODE", "true")
os.environ.setdefault("STAGE", "dev")
os.environ.setdefault("FRONTEND_URL", "http://localhost:5173")
os.environ.setdefault("PLACE_INDEX", "kb-test-places")
os.environ.setdefault("EVENT_BUS", "default")


@pytest.fixture(scope="session")
def repo_root() -> Path:
    return REPO


@pytest.fixture(scope="session")
def sample_event():
    path = REPO / "data" / "sample_event.json"
    if not path.exists():
        pytest.skip("data/sample_event.json not merged yet (Person B)")
    return json.loads(path.read_text(encoding="utf-8"))


@pytest.fixture
def load_app():
    """load_app("venue") -> the module functions/venue/app.py, under a unique name."""
    def _load(name: str, filename: str = "app.py"):
        file = BACKEND / "functions" / name / filename
        mod_name = f"fn_{name}_{Path(filename).stem}"
        spec = importlib.util.spec_from_file_location(mod_name, file)
        module = importlib.util.module_from_spec(spec)
        sys.modules[mod_name] = module
        spec.loader.exec_module(module)
        return module
    return _load


@pytest.fixture
def ddb():
    """Moto DynamoDB with the single-table design (PK/SK + GSI1)."""
    import boto3
    from moto import mock_aws

    from kb import clients

    with mock_aws():
        clients.reset_cache()
        boto3.client("dynamodb", region_name="ap-south-1").create_table(
            TableName=os.environ["TABLE_NAME"],
            BillingMode="PAY_PER_REQUEST",
            AttributeDefinitions=[
                {"AttributeName": n, "AttributeType": "S"} for n in ("PK", "SK", "GSI1PK", "GSI1SK")
            ],
            KeySchema=[{"AttributeName": "PK", "KeyType": "HASH"}, {"AttributeName": "SK", "KeyType": "RANGE"}],
            GlobalSecondaryIndexes=[{
                "IndexName": "GSI1",
                "KeySchema": [{"AttributeName": "GSI1PK", "KeyType": "HASH"},
                              {"AttributeName": "GSI1SK", "KeyType": "RANGE"}],
                "Projection": {"ProjectionType": "ALL"},
            }],
        )
        yield clients.table()
        clients.reset_cache()


def api_event(route_key: str, *, path_params: dict | None = None, body: dict | None = None,
              query: dict | None = None, sub: str | None = "user-1") -> dict:
    """Build an HTTP API (payload v2) event for handler tests."""
    method, raw_path = route_key.split(" ", 1)
    ev = {
        "routeKey": route_key,
        "rawPath": raw_path,
        "pathParameters": path_params or {},
        "queryStringParameters": query,
        "body": json.dumps(body) if body is not None else None,
        "isBase64Encoded": False,
        "requestContext": {"http": {"method": method, "sourceIp": "1.2.3.4"}},
    }
    if sub:
        ev["requestContext"]["authorizer"] = {"jwt": {"claims": {"sub": sub}}}
    return ev


@pytest.fixture
def make_api_event():
    return api_event
