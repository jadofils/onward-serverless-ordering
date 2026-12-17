"""Orders part, API: a customer places an order and sees their own orders.

Placing an order only saves it. Announcing it (OrderPlaced) is done by the pipe on the orders
table's stream, so a broken email system or deliveries part can never block an order.
"""

import os
import uuid
from datetime import datetime, timezone

import boto3

from onward.http import api_handler, clean_text, json_body

TABLE = boto3.resource("dynamodb").Table(os.environ["ORDERS_TABLE"])


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _view(item):
    """What a customer sees about their order."""
    return {
        "orderId": item["orderId"],
        "description": item["description"],
        "address": item["address"],
        "status": item["status"],
        "placedAt": item["placedAt"],
        "deliveredAt": item.get("deliveredAt"),
    }


@api_handler("customers")
def create_order(event, customer_id):
    body = json_body(event)
    order = {
        "orderId": str(uuid.uuid4()),
        "customerId": customer_id,  # an opaque user ID, never an email address
        "description": clean_text(body.get("description"), "description", 200),
        "address": clean_text(body.get("address"), "address", 300),
        "status": "PLACED",
        "placedAt": _now(),
    }
    TABLE.put_item(Item=order, ConditionExpression="attribute_not_exists(orderId)")
    return 201, _view(order)


@api_handler("customers")
def list_orders(event, customer_id):
    result = TABLE.query(
        IndexName="by-customer",
        KeyConditionExpression="customerId = :c",
        ExpressionAttributeValues={":c": customer_id},
        ScanIndexForward=False,
        Limit=50,
    )
    return 200, {"orders": [_view(i) for i in result.get("Items", [])]}
