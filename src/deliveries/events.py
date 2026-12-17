"""Deliveries part, events: every OrderPlaced event becomes an open delivery for the riders.

The deliveries part keeps its own copy of what riders need (what and where). It stores the
customer's opaque user ID only to put it on the OrderDelivered event; riders never see it.
A repeated OrderPlaced event finds the delivery already there and changes nothing.
"""

import os

import boto3

from onward.messages import process_batch, required

TABLE = boto3.resource("dynamodb").Table(os.environ["DELIVERIES_TABLE"])


def _register(detail):
    order_id, customer_id, description, address, placed_at = required(
        detail, "orderId", "customerId", "description", "address", "placedAt"
    )
    try:
        TABLE.put_item(
            Item={
                "orderId": order_id,
                "customerId": customer_id,
                "description": description,
                "address": address,
                "placedAt": placed_at,
                "status": "OPEN",
            },
            ConditionExpression="attribute_not_exists(orderId)",
        )
    except TABLE.meta.client.exceptions.ConditionalCheckFailedException:
        pass  # already registered: a duplicate message does no harm


def register_delivery(event, context):
    return process_batch(event, _register)
