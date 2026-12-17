"""Notifications: rider alerts and customer alerts, each with its own queue and function.

Each email is sent at most once per order (idempotency table), so a repeated, redriven or
replayed event never sends a second email.

- Rider alert: one SNS publish to the riders' topic; every confirmed rider gets it. The message
  says what and where, never who the customer is.
- Customer alert: one SNS publish to the customers' topic with a `customerId` attribute. Each
  customer's subscription filters on their own ID, so only that customer gets it. This code never
  sees an email address.
"""

import os

import boto3

from onward.idempotency import run_once
from onward.messages import process_batch, required

SNS = boto3.client("sns")


def _alert_riders(detail):
    order_id, description, address = required(detail, "orderId", "description", "address")

    def send():
        SNS.publish(
            TopicArn=os.environ["RIDER_TOPIC_ARN"],
            Subject="New Onward order waiting",
            Message=(
                "A new order is waiting for delivery.\n\n"
                f"Order: {order_id}\n"
                f"Item: {description}\n"
                f"Deliver to: {address}\n\n"
                "Sign in to the Onward app to see all open orders."
            ),
        )

    run_once(f"rider-alert#{order_id}", send)


def _alert_customer(detail):
    order_id, customer_id = required(detail, "orderId", "customerId")
    description = detail.get("description") or "your parcel"

    def send():
        SNS.publish(
            TopicArn=os.environ["CUSTOMER_TOPIC_ARN"],
            Subject="Your Onward order has been delivered",
            Message=(
                f"Good news: your order ({description}) has been delivered.\n\n"
                f"Order: {order_id}\n\n"
                "A photo of the delivery was taken as proof."
            ),
            MessageAttributes={"customerId": {"DataType": "String", "StringValue": customer_id}},
        )

    run_once(f"customer-alert#{order_id}", send)


def rider_alert(event, context):
    return process_batch(event, _alert_riders)


def customer_alert(event, context):
    return process_batch(event, _alert_customer)
