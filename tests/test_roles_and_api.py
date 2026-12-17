"""Head of Security checks: the backend refuses the wrong role, and riders never see who the customer is."""

import json

from botocore.exceptions import ClientError

from conftest import api_event, load
from onward.auth import groups_from_claims

orders_api = load("src/orders/api.py", "orders_api")
deliveries_api = load("src/deliveries/api.py", "deliveries_api")


class FakeTable:
    def __init__(self, items=None):
        self.items = items or []
        self.put = []
        self.updates = []

    def put_item(self, **kwargs):
        self.put.append(kwargs["Item"])

    def query(self, **kwargs):
        return {"Items": self.items}

    def get_item(self, Key):
        found = [i for i in self.items if i["orderId"] == Key["orderId"]]
        return {"Item": found[0]} if found else {}

    def update_item(self, **kwargs):
        self.updates.append(kwargs)


def status(resp):
    return resp["statusCode"]


def test_groups_claim_formats():
    assert groups_from_claims({"cognito:groups": "[riders]"}) == {"riders"}
    assert groups_from_claims({"cognito:groups": "[customers riders]"}) == {"customers", "riders"}
    assert groups_from_claims({"cognito:groups": ["customers"]}) == {"customers"}
    assert groups_from_claims({}) == set()


def test_rider_cannot_place_an_order():
    orders_api.TABLE = FakeTable()
    resp = orders_api.create_order(api_event("[riders]", body={"description": "x", "address": "y"}), None)
    assert status(resp) == 403
    assert orders_api.TABLE.put == []


def test_customer_cannot_list_deliveries():
    deliveries_api.TABLE = FakeTable()
    assert status(deliveries_api.list_open(api_event("[customers]"), None)) == 403


def test_user_with_no_group_or_both_groups_is_refused():
    deliveries_api.TABLE = FakeTable()
    assert status(deliveries_api.list_open(api_event(None), None)) == 403
    assert status(deliveries_api.list_open(api_event("[customers riders]"), None)) == 403


def test_customer_places_an_order():
    orders_api.TABLE = FakeTable()
    resp = orders_api.create_order(
        api_event("[customers]", sub="cust-9", body={"description": "Shoes", "address": "12 Ring Road"}), None
    )
    assert status(resp) == 201
    saved = orders_api.TABLE.put[0]
    assert saved["customerId"] == "cust-9" and saved["status"] == "PLACED"
    assert "email" not in saved


def test_order_text_that_could_break_event_json_is_refused():
    orders_api.TABLE = FakeTable()
    resp = orders_api.create_order(
        api_event("[customers]", body={"description": 'Box "fragile"', "address": "Accra"}), None
    )
    assert status(resp) == 400
    assert orders_api.TABLE.put == []


def test_riders_see_what_and_where_but_not_who():
    deliveries_api.TABLE = FakeTable(
        [
            {
                "orderId": "o1",
                "customerId": "cust-9",
                "customerEmail": "should-never-show@example.com",
                "description": "Shoes",
                "address": "12 Ring Road",
                "placedAt": "2026-12-17T10:00:00+00:00",
                "status": "OPEN",
            }
        ]
    )
    resp = deliveries_api.list_open(api_event("[riders]"), None)
    body = json.loads(resp["body"])
    assert status(resp) == 200
    assert set(body["deliveries"][0]) == {"orderId", "description", "address", "placedAt"}
    assert "cust-9" not in resp["body"] and "@" not in resp["body"]


ORDER_ID = "3f0f5c3e-1b2a-4c5d-8e9f-0a1b2c3d4e5f"
PHOTO_KEY = f"photos/{ORDER_ID}/0a1b2c3d-4e5f-4a6b-8c7d-9e0f1a2b3c4d"


class FakeS3:
    def __init__(self, exists=True):
        self.exists = exists
        self.posts = []

    def generate_presigned_post(self, **kwargs):
        self.posts.append(kwargs)
        return {"url": "https://photos.s3.eu-west-1.amazonaws.com/", "fields": {"key": kwargs["Key"]}}

    def head_object(self, **kwargs):
        if not self.exists:
            raise ClientError({"Error": {"Code": "404"}}, "HeadObject")
        return {"ContentType": "image/jpeg"}


def test_photo_upload_form_is_limited_to_one_key_images_and_size():
    deliveries_api.TABLE = FakeTable([{"orderId": ORDER_ID, "status": "OPEN"}])
    deliveries_api.S3 = FakeS3()
    resp = deliveries_api.create_photo_upload(
        api_event("[riders]", body={"contentType": "image/png"}, path={"orderId": ORDER_ID}), None
    )
    assert status(resp) == 200
    post = deliveries_api.S3.posts[0]
    assert post["Key"].startswith(f"photos/{ORDER_ID}/")
    assert ["content-length-range", 1, deliveries_api.MAX_PHOTO_BYTES] in post["Conditions"]
    assert post["ExpiresIn"] == 300


def test_photo_upload_refuses_non_images():
    deliveries_api.TABLE = FakeTable([{"orderId": ORDER_ID, "status": "OPEN"}])
    resp = deliveries_api.create_photo_upload(
        api_event("[riders]", body={"contentType": "application/pdf"}, path={"orderId": ORDER_ID}), None
    )
    assert status(resp) == 400


def test_cannot_complete_without_the_photo():
    deliveries_api.TABLE = FakeTable()
    deliveries_api.S3 = FakeS3(exists=False)
    resp = deliveries_api.complete_delivery(
        api_event("[riders]", body={"photoKey": PHOTO_KEY}, path={"orderId": ORDER_ID}), None
    )
    assert status(resp) == 400
    assert deliveries_api.TABLE.updates == []


def test_photo_key_from_another_delivery_is_refused():
    deliveries_api.S3 = FakeS3()
    other = "photos/aaaaaaaa-1b2a-4c5d-8e9f-0a1b2c3d4e5f/0a1b2c3d-4e5f-4a6b-8c7d-9e0f1a2b3c4d"
    resp = deliveries_api.complete_delivery(
        api_event("[riders]", body={"photoKey": other}, path={"orderId": ORDER_ID}), None
    )
    assert status(resp) == 400


def test_complete_marks_delivered_only_if_open():
    deliveries_api.TABLE = FakeTable()
    deliveries_api.S3 = FakeS3()
    resp = deliveries_api.complete_delivery(
        api_event("[riders]", sub="rider-1", body={"photoKey": PHOTO_KEY}, path={"orderId": ORDER_ID}), None
    )
    assert status(resp) == 200
    update = deliveries_api.TABLE.updates[0]
    assert update["ConditionExpression"] == "#s = :open"
    assert update["ExpressionAttributeValues"][":rider"] == "rider-1"
