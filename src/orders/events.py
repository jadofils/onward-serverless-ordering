"""Orders part, events: when a delivery is completed, mark the order delivered in our own table.

The orders part never reads the deliveries table; it learns about deliveries only from the
OrderDelivered event in its inbox queue. Setting DELIVERED twice is harmless (idempotent).
"""

import os
from datetime import datetime, timezone

import boto3

from onward.messages import Unprocessable, process_batch, required

TABLE = boto3.resource("dynamodb").Table(os.environ["ORDERS_TABLE"])


def _mark(detail):
    (order_id,) = required(detail, "orderId")
    delivered_at = detail.get("deliveredAt") or datetime.now(timezone.utc).isoformat(timespec="seconds")
    try:
        TABLE.update_item(
            Key={"orderId": order_id},
            UpdateExpression="SET #s = :delivered, deliveredAt = if_not_exists(deliveredAt, :at)",
            ConditionExpression="attribute_exists(orderId)",
            ExpressionAttributeNames={"#s": "status"},
            ExpressionAttributeValues={":delivered": "DELIVERED", ":at": delivered_at},
        )
    except TABLE.meta.client.exceptions.ConditionalCheckFailedException:
        raise Unprocessable(f"order {order_id} does not exist in the orders table")


def mark_delivered(event, context):
    return process_batch(event, _mark)
