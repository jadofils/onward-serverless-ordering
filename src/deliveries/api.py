"""Deliveries part, API: riders see open orders, upload a photo, and complete the delivery.

Photos never pass through this code. A rider asks for a signed upload form (presigned POST);
the browser sends the photo straight to the private S3 bucket. Completing the delivery only
checks that the photo exists, then marks the delivery DELIVERED. Announcing it (OrderDelivered)
is done by the pipe on the deliveries table's stream.
"""

import os
import re
import uuid
from datetime import datetime, timezone

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError

from onward.http import BadRequest, Conflict, NotFound, api_handler, json_body, path_id

REGION = os.environ.get("AWS_REGION", "eu-west-1")
TABLE = boto3.resource("dynamodb").Table(os.environ["DELIVERIES_TABLE"])
BUCKET = os.environ.get("PHOTOS_BUCKET", "")
MAX_PHOTO_BYTES = int(os.environ.get("MAX_PHOTO_BYTES", "10000000"))
UPLOAD_SECONDS = 300
ALLOWED_TYPES = {"image/jpeg", "image/png", "image/webp", "image/heic"}

# Regional, virtual-hosted endpoint so the browser posts straight to the bucket's Region.
S3 = boto3.client(
    "s3",
    region_name=REGION,
    endpoint_url=f"https://s3.{REGION}.amazonaws.com",
    config=Config(signature_version="s3v4", s3={"addressing_style": "virtual"}),
)


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@api_handler("riders")
def list_open(event, rider_id):
    result = TABLE.query(
        IndexName="by-status",
        KeyConditionExpression="#s = :open",
        ExpressionAttributeNames={"#s": "status"},
        ExpressionAttributeValues={":open": "OPEN"},
        ScanIndexForward=True,
        Limit=100,
    )
    # What to deliver and where. Never who: no customer ID, name or email leaves this function.
    deliveries = [
        {
            "orderId": i["orderId"],
            "description": i["description"],
            "address": i["address"],
            "placedAt": i["placedAt"],
        }
        for i in result.get("Items", [])
    ]
    return 200, {"deliveries": deliveries}


def _open_delivery(order_id):
    item = TABLE.get_item(Key={"orderId": order_id}).get("Item")
    if not item:
        raise NotFound("no such delivery")
    if item.get("status") != "OPEN":
        raise Conflict("this delivery is already completed")
    return item


@api_handler("riders")
def create_photo_upload(event, rider_id):
    order_id = path_id(event)
    content_type = json_body(event).get("contentType", "image/jpeg")
    if content_type not in ALLOWED_TYPES:
        raise BadRequest("contentType must be one of " + ", ".join(sorted(ALLOWED_TYPES)))
    _open_delivery(order_id)
    key = f"photos/{order_id}/{uuid.uuid4()}"
    form = S3.generate_presigned_post(
        Bucket=BUCKET,
        Key=key,
        Fields={"Content-Type": content_type},
        Conditions=[
            {"Content-Type": content_type},
            ["content-length-range", 1, MAX_PHOTO_BYTES],
        ],
        ExpiresIn=UPLOAD_SECONDS,
    )
    return 200, {"url": form["url"], "fields": form["fields"], "photoKey": key, "expiresIn": UPLOAD_SECONDS}


@api_handler("riders")
def complete_delivery(event, rider_id):
    order_id = path_id(event)
    photo_key = json_body(event).get("photoKey", "")
    if not isinstance(photo_key, str) or not re.fullmatch(
        rf"photos/{re.escape(order_id)}/[0-9a-f-]{{36}}", photo_key
    ):
        raise BadRequest("photoKey must be the key returned by photo-upload for this delivery")
    try:
        head = S3.head_object(Bucket=BUCKET, Key=photo_key)
    except ClientError:
        raise BadRequest("the photo has not been uploaded yet")
    if not str(head.get("ContentType", "")).startswith("image/"):
        raise BadRequest("the uploaded file is not an image")
    try:
        TABLE.update_item(
            Key={"orderId": order_id},
            UpdateExpression="SET #s = :delivered, deliveredAt = :at, riderId = :rider, photoKey = :key",
            ConditionExpression="#s = :open",
            ExpressionAttributeNames={"#s": "status"},
            ExpressionAttributeValues={
                ":delivered": "DELIVERED",
                ":open": "OPEN",
                ":at": _now(),
                ":rider": rider_id,
                ":key": photo_key,
            },
        )
    except TABLE.meta.client.exceptions.ConditionalCheckFailedException:
        raise Conflict("this delivery does not exist or is already completed")
    return 200, {"orderId": order_id, "status": "DELIVERED"}
