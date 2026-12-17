"""Reliable queue processing: each message succeeds or fails on its own.

SQS delivers EventBridge events to a function in batches. If one message cannot be processed,
only that message is reported as failed (ReportBatchItemFailures). The good ones are deleted;
the bad one is retried, and after maxReceiveCount attempts SQS moves it to the dead-letter queue.
"""

import json
import logging

logger = logging.getLogger()
logger.setLevel(logging.INFO)


class Unprocessable(Exception):
    """The message can never be processed as it is (missing or invalid fields)."""


def required(detail, *fields):
    missing = [f for f in fields if not isinstance(detail.get(f), str) or not detail.get(f)]
    if missing:
        raise Unprocessable("missing or invalid fields: " + ", ".join(missing))
    return [detail[f] for f in fields]


def process_batch(event, handle_detail):
    """Call handle_detail(detail) for each SQS record; return the IDs of the ones that failed."""
    failures = []
    for record in event.get("Records", []):
        message_id = record.get("messageId")
        try:
            envelope = json.loads(record["body"])
            detail = envelope.get("detail") if isinstance(envelope, dict) else None
            if not isinstance(detail, dict):
                raise Unprocessable("message is not an EventBridge event with a detail object")
            handle_detail(detail)
            logger.info("processed message=%s type=%s", message_id, envelope.get("detail-type"))
        except Exception as e:  # one bad message must never fail the whole batch
            logger.error(
                "failed message=%s attempt=%s reason=%s: %s",
                message_id,
                record.get("attributes", {}).get("ApproximateReceiveCount"),
                type(e).__name__,
                e,
            )
            failures.append({"itemIdentifier": message_id})
    return {"batchItemFailures": failures}
