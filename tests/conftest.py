"""Test setup: put the shared layer on the path and give boto3 a Region and table names.

No test talks to AWS: each test replaces the module's table or client with a small fake.
"""

import importlib.util
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "layers" / "common" / "python"))

os.environ.setdefault("AWS_DEFAULT_REGION", "eu-west-1")
os.environ.setdefault("AWS_REGION", "eu-west-1")
os.environ.setdefault("AWS_ACCESS_KEY_ID", "testing")
os.environ.setdefault("AWS_SECRET_ACCESS_KEY", "testing")
os.environ.setdefault("ORDERS_TABLE", "orders")
os.environ.setdefault("DELIVERIES_TABLE", "deliveries")
os.environ.setdefault("PHOTOS_BUCKET", "photos")
os.environ.setdefault("IDEMPOTENCY_TABLE", "sent")
os.environ.setdefault("RIDER_TOPIC_ARN", "arn:aws:sns:eu-west-1:111122223333:riders")
os.environ.setdefault("CUSTOMER_TOPIC_ARN", "arn:aws:sns:eu-west-1:111122223333:customers")


def load(relative_path, name):
    """Import a handler file under a unique name (two parts both have an events.py)."""
    spec = importlib.util.spec_from_file_location(name, ROOT / relative_path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def api_event(groups, sub="user-1", body=None, path=None):
    import json

    return {
        "routeKey": "TEST",
        "requestContext": {"authorizer": {"jwt": {"claims": {"sub": sub, "cognito:groups": groups}}}},
        "body": json.dumps(body) if body is not None else None,
        "pathParameters": path or {},
    }


def sqs_event(*details):
    import json

    return {
        "Records": [
            {"messageId": f"m{i}", "body": d if isinstance(d, str) else json.dumps({"detail-type": "T", "detail": d})}
            for i, d in enumerate(details)
        ]
    }
