"""Do a side effect (send an email) at most once per business key, even if the message repeats.

Queues deliver at least once, so the same event can arrive twice (a retry, a redrive, a replay).
Before sending, the function claims the key with a conditional write:

    new key                      -> claim it, send, mark COMPLETED
    COMPLETED                    -> already sent: do nothing
    IN_PROGRESS, lock expired    -> the previous attempt died: claim it again and send
    IN_PROGRESS, lock still held -> another attempt is sending right now: retry later

If sending fails, the claim is removed so the next retry can send.
"""

import os
import time

import boto3

LOCK_SECONDS = 50          # shorter than the queues' 60 s visibility timeout
KEEP_SECONDS = 30 * 86400  # remember sent emails for 30 days (DynamoDB TTL removes them after)

_dynamodb = None


def _client():
    global _dynamodb
    if _dynamodb is None:
        _dynamodb = boto3.client("dynamodb")
    return _dynamodb


class InProgress(Exception):
    """Another attempt holds the claim; the message will be retried."""


def run_once(key, action, table=None, now=None):
    """Run action() once for `key`. Returns True if it ran now, False if it had already run."""
    client = _client()
    table = table or os.environ["IDEMPOTENCY_TABLE"]
    now = int(now if now is not None else time.time())
    item_key = {"pk": {"S": key}}
    try:
        client.put_item(
            TableName=table,
            Item={
                **item_key,
                "status": {"S": "IN_PROGRESS"},
                "lockUntil": {"N": str(now + LOCK_SECONDS)},
                "expiresAt": {"N": str(now + KEEP_SECONDS)},
            },
            ConditionExpression="attribute_not_exists(pk) OR (#s = :in_progress AND lockUntil < :now)",
            ExpressionAttributeNames={"#s": "status"},
            ExpressionAttributeValues={":in_progress": {"S": "IN_PROGRESS"}, ":now": {"N": str(now)}},
            ReturnValuesOnConditionCheckFailure="ALL_OLD",
        )
    except client.exceptions.ConditionalCheckFailedException as e:
        old = e.response.get("Item", {})
        if old.get("status", {}).get("S") == "COMPLETED":
            return False
        raise InProgress(key)

    try:
        action()
    except Exception:
        client.delete_item(TableName=table, Key=item_key)
        raise

    client.update_item(
        TableName=table,
        Key=item_key,
        UpdateExpression="SET #s = :done REMOVE lockUntil",
        ExpressionAttributeNames={"#s": "status"},
        ExpressionAttributeValues={":done": {"S": "COMPLETED"}},
    )
    return True
