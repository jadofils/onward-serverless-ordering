"""HTTP API helpers: one wrapper turns role checks and validation errors into clean responses."""

import base64
import functools
import json
import logging
import re

from onward.auth import Forbidden, require_role

logger = logging.getLogger()
logger.setLevel(logging.INFO)

# Free text must be safe to place inside a JSON string by the event pipes' input templates,
# so double quotes, backslashes and control characters are refused.
_UNSAFE_TEXT = re.compile(r'["\\\x00-\x1f\x7f]')
_UUID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")


class BadRequest(Exception):
    pass


class NotFound(Exception):
    pass


class Conflict(Exception):
    pass


def response(status, body):
    return {
        "statusCode": status,
        "headers": {"content-type": "application/json", "cache-control": "no-store"},
        "body": json.dumps(body),
    }


def json_body(event):
    raw = event.get("body") or "{}"
    if event.get("isBase64Encoded"):
        raw = base64.b64decode(raw).decode("utf-8")
    try:
        body = json.loads(raw)
    except ValueError:
        raise BadRequest("body must be JSON")
    if not isinstance(body, dict):
        raise BadRequest("body must be a JSON object")
    return body


def clean_text(value, field, max_len):
    if not isinstance(value, str):
        raise BadRequest(f"{field} is required")
    value = value.strip()
    if not value or len(value) > max_len:
        raise BadRequest(f"{field} must be 1 to {max_len} characters")
    if _UNSAFE_TEXT.search(value):
        raise BadRequest(f'{field} may not contain double quotes, backslashes or control characters')
    return value


def path_id(event, name="orderId"):
    value = (event.get("pathParameters") or {}).get(name, "")
    if not _UUID.match(value):
        raise BadRequest(f"{name} is not a valid id")
    return value


def api_handler(role):
    """Wrap a route: enforce `role`, call fn(event, user_id) -> (status, body), map errors to HTTP codes."""

    def decorate(fn):
        @functools.wraps(fn)
        def wrapper(event, context):
            try:
                user_id = require_role(event, role)
                status, body = fn(event, user_id)
                return response(status, body)
            except Forbidden as e:
                logger.warning("refused: %s route=%s", e, event.get("routeKey"))
                return response(403, {"message": "Forbidden: " + str(e)})
            except BadRequest as e:
                return response(400, {"message": str(e)})
            except NotFound as e:
                return response(404, {"message": str(e)})
            except Conflict as e:
                return response(409, {"message": str(e)})
            except Exception:
                logger.exception("unexpected error route=%s", event.get("routeKey"))
                return response(500, {"message": "Internal error"})

        return wrapper

    return decorate
