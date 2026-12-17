"""CloudFormation custom resource: create the rider accounts Onward has hired.

For each email in RiderEmails (a deploy-time parameter, not stored in Git):
  1. create the Cognito user if missing. Cognito generates a temporary password and emails it,
     so no password ever exists in the repository, the template or this code;
  2. add the user to the riders group;
  3. subscribe the email to rider alerts (the rider confirms once by email).

Safe to run again on every deploy: existing riders and subscriptions are left as they are.
An email that already belongs to a customer is refused, so nobody can hold both roles.
"""

import json
import logging
import re
import urllib.request

import boto3

logger = logging.getLogger()
logger.setLevel(logging.INFO)

COGNITO = boto3.client("cognito-idp")
SNS = boto3.client("sns")
EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _send(event, status, reason="", data=None):
    body = json.dumps(
        {
            "Status": status,
            "Reason": reason or "See the rider seeder log group",
            "PhysicalResourceId": event.get("PhysicalResourceId") or "rider-accounts",
            "StackId": event["StackId"],
            "RequestId": event["RequestId"],
            "LogicalResourceId": event["LogicalResourceId"],
            "Data": data or {},
        }
    ).encode("utf-8")
    request = urllib.request.Request(
        event["ResponseURL"], data=body, method="PUT", headers={"Content-Type": ""}
    )
    with urllib.request.urlopen(request, timeout=10) as response:
        response.read()


def _subscribed_emails(topic_arn):
    emails = set()
    for page in SNS.get_paginator("list_subscriptions_by_topic").paginate(TopicArn=topic_arn):
        for sub in page.get("Subscriptions", []):
            if sub.get("Protocol") == "email":
                emails.add(sub["Endpoint"].lower())
    return emails


def _ensure_rider(pool_id, group, email):
    try:
        COGNITO.admin_get_user(UserPoolId=pool_id, Username=email)
        groups = {
            g["GroupName"]
            for g in COGNITO.admin_list_groups_for_user(UserPoolId=pool_id, Username=email)["Groups"]
        }
        if groups - {group}:
            raise ValueError("a rider email already belongs to another role; use a different email")
        created = False
    except COGNITO.exceptions.UserNotFoundException:
        COGNITO.admin_create_user(
            UserPoolId=pool_id,
            Username=email,
            UserAttributes=[
                {"Name": "email", "Value": email},
                {"Name": "email_verified", "Value": "true"},
            ],
            DesiredDeliveryMediums=["EMAIL"],
        )
        created = True
    COGNITO.admin_add_user_to_group(UserPoolId=pool_id, Username=email, GroupName=group)
    return created


def seed(props):
    emails = sorted({e.strip().lower() for e in props.get("Emails", "").split(",") if e.strip()})
    bad = [e for e in emails if not EMAIL.match(e)]
    if bad:
        raise ValueError(f"{len(bad)} rider email(s) are not valid addresses")
    if len(emails) < 2:
        raise ValueError("at least two rider emails are required")

    subscribed = _subscribed_emails(props["TopicArn"])
    created = 0
    for email in emails:
        if _ensure_rider(props["UserPoolId"], props["GroupName"], email):
            created += 1
        if email not in subscribed:
            SNS.subscribe(TopicArn=props["TopicArn"], Protocol="email", Endpoint=email)
    # Counts only: rider email addresses are personal data and are not logged.
    logger.info("riders: %d listed, %d created now", len(emails), created)
    return {"RiderCount": str(len(emails))}


def handler(event, context):
    try:
        data = {}
        if event["RequestType"] in ("Create", "Update"):
            data = seed(event["ResourceProperties"])
        # Delete: rider accounts go with the user pool; nothing to undo here.
        _send(event, "SUCCESS", data=data)
    except Exception as e:
        logger.exception("rider seeding failed")
        _send(event, "FAILED", reason=f"Rider seeding failed: {e}"[:250])
