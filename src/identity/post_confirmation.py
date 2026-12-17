"""Cognito post-confirmation trigger: every self-registered user becomes a customer.

Only a user who signed themselves up and confirmed their email reaches this branch
(PostConfirmation_ConfirmSignUp). Riders are created by the deployment with AdminCreateUser,
which never triggers it, so signing up can never make anyone a rider.
"""

import json
import logging
import os

import boto3

logger = logging.getLogger()
logger.setLevel(logging.INFO)

COGNITO = boto3.client("cognito-idp")
SNS = boto3.client("sns")


def handler(event, context):
    if event.get("triggerSource") != "PostConfirmation_ConfirmSignUp":
        return event  # e.g. a confirmed password reset: nothing to do

    attributes = event["request"]["userAttributes"]
    user_id = attributes["sub"]

    COGNITO.admin_add_user_to_group(
        UserPoolId=event["userPoolId"],
        Username=event["userName"],
        GroupName=os.environ.get("CUSTOMERS_GROUP", "customers"),
    )

    # Delivery emails: the subscription only accepts messages carrying this customer's ID.
    # AWS emails a confirmation link first (expected in this lab). A failure here must not
    # stop the sign-up, so it is logged, not raised.
    email = attributes.get("email")
    if email:
        try:
            SNS.subscribe(
                TopicArn=os.environ["CUSTOMER_TOPIC_ARN"],
                Protocol="email",
                Endpoint=email,
                Attributes={
                    "FilterPolicy": json.dumps({"customerId": [user_id]}),
                    "FilterPolicyScope": "MessageAttributes",
                },
            )
        except Exception:
            logger.exception("could not subscribe customer %s to delivery emails", user_id)

    logger.info("new customer %s added to the customers group", user_id)
    return event
