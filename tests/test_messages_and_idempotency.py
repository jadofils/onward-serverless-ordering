"""CTO and Head of Operations checks: bad messages do not block good ones, and no email is sent twice."""

import pytest

from conftest import load, sqs_event
from onward import idempotency

notifications = load("src/notifications/handlers.py", "notifications")
deliveries_events = load("src/deliveries/events.py", "deliveries_events")


class ConditionalCheckFailedException(Exception):
    def __init__(self, item=None):
        super().__init__("condition failed")
        self.response = {"Item": item} if item else {}


class FakeDynamoClient:
    """Just enough of the DynamoDB client for the idempotency helper."""

    class exceptions:
        ConditionalCheckFailedException = ConditionalCheckFailedException

    def __init__(self):
        self.items = {}

    def put_item(self, TableName, Item, ConditionExpression, ExpressionAttributeValues, **kw):
        key = Item["pk"]["S"]
        old = self.items.get(key)
        now = int(ExpressionAttributeValues[":now"]["N"])
        if old and not (old["status"]["S"] == "IN_PROGRESS" and int(old["lockUntil"]["N"]) < now):
            raise ConditionalCheckFailedException(old)
        self.items[key] = dict(Item)

    def update_item(self, TableName, Key, **kw):
        self.items[Key["pk"]["S"]]["status"] = {"S": "COMPLETED"}

    def delete_item(self, TableName, Key):
        self.items.pop(Key["pk"]["S"], None)


class FakeSns:
    def __init__(self, fail=False):
        self.published = []
        self.fail = fail

    def publish(self, **kwargs):
        if self.fail:
            raise RuntimeError("SNS is down")
        self.published.append(kwargs)


@pytest.fixture(autouse=True)
def fakes():
    idempotency._dynamodb = FakeDynamoClient()
    notifications.SNS = FakeSns()
    yield


ORDER = {"orderId": "o-1", "customerId": "cust-9", "description": "Shoes", "address": "12 Ring Road"}


def test_the_same_order_event_twice_emails_riders_once():
    first = notifications.rider_alert(sqs_event(ORDER), None)
    second = notifications.rider_alert(sqs_event(ORDER), None)  # a retry, redrive or replay
    assert first["batchItemFailures"] == [] and second["batchItemFailures"] == []
    assert len(notifications.SNS.published) == 1


def test_rider_email_does_not_contain_the_customer():
    notifications.rider_alert(sqs_event(ORDER), None)
    message = notifications.SNS.published[0]["Message"]
    assert "cust-9" not in message and "Shoes" in message


def test_customer_email_is_addressed_by_filter_attribute_and_sent_once():
    delivered = {"orderId": "o-1", "customerId": "cust-9", "description": "Shoes"}
    notifications.customer_alert(sqs_event(delivered), None)
    notifications.customer_alert(sqs_event(delivered), None)
    assert len(notifications.SNS.published) == 1
    attrs = notifications.SNS.published[0]["MessageAttributes"]
    assert attrs["customerId"]["StringValue"] == "cust-9"


def test_malformed_message_fails_alone_and_good_ones_are_sent():
    event = sqs_event(ORDER, {"orderId": "o-2"}, "not json at all", dict(ORDER, orderId="o-3"))
    result = notifications.rider_alert(event, None)
    assert result["batchItemFailures"] == [{"itemIdentifier": "m1"}, {"itemIdentifier": "m2"}]
    assert len(notifications.SNS.published) == 2


def test_failed_send_is_retried_later_and_then_sent_once():
    notifications.SNS = FakeSns(fail=True)
    failed = notifications.rider_alert(sqs_event(ORDER), None)
    assert failed["batchItemFailures"] == [{"itemIdentifier": "m0"}]   # SQS will retry it
    notifications.SNS = FakeSns()                                        # the part is repaired
    notifications.rider_alert(sqs_event(ORDER), None)
    notifications.rider_alert(sqs_event(ORDER), None)
    assert len(notifications.SNS.published) == 1


def test_claim_left_by_a_crashed_attempt_is_taken_over_after_the_lock():
    client = idempotency._dynamodb
    client.items["rider-alert#o-1"] = {"pk": {"S": "rider-alert#o-1"}, "status": {"S": "IN_PROGRESS"}, "lockUntil": {"N": "100"}}
    with pytest.raises(idempotency.InProgress):
        idempotency.run_once("rider-alert#o-1", lambda: None, table="sent", now=50)
    assert idempotency.run_once("rider-alert#o-1", lambda: None, table="sent", now=200) is True


class FakeDeliveriesTable:
    class meta:
        class client:
            class exceptions:
                ConditionalCheckFailedException = ConditionalCheckFailedException

    def __init__(self):
        self.items = {}

    def put_item(self, Item, ConditionExpression):
        if Item["orderId"] in self.items:
            raise ConditionalCheckFailedException()
        self.items[Item["orderId"]] = Item


def test_duplicate_order_placed_creates_one_delivery():
    deliveries_events.TABLE = FakeDeliveriesTable()
    placed = dict(ORDER, placedAt="2026-12-17T10:00:00+00:00")
    result = deliveries_events.register_delivery(sqs_event(placed, placed), None)
    assert result["batchItemFailures"] == []
    assert list(deliveries_events.TABLE.items) == ["o-1"]
    assert deliveries_events.TABLE.items["o-1"]["status"] == "OPEN"
