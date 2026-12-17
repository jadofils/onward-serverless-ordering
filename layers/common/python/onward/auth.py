"""Who is calling, and may they? Enforced on the backend for every API route.

API Gateway has already checked the Cognito token's signature, issuer, audience and expiry.
Here we read the caller's groups from that verified token and allow exactly one role.
"""

import re

ROLES = {"customers", "riders"}


class Forbidden(Exception):
    """The caller is signed in but does not have the role this route needs."""


def groups_from_claims(claims):
    """Return the caller's Cognito groups as a set.

    HTTP API passes `cognito:groups` as a string such as "[riders]" or "[a b]";
    other integrations pass a real list. Both are handled.
    """
    raw = claims.get("cognito:groups")
    if raw is None:
        return set()
    if isinstance(raw, (list, tuple)):
        return {str(g) for g in raw}
    return {g for g in re.split(r"[\[\],\s]+", str(raw)) if g}


def require_role(event, role):
    """Return the caller's user ID (sub) if they hold `role` and no other role; else raise Forbidden."""
    if role not in ROLES:
        raise ValueError(f"unknown role {role}")
    try:
        claims = event["requestContext"]["authorizer"]["jwt"]["claims"]
    except (KeyError, TypeError):
        raise Forbidden("no verified token")
    groups = groups_from_claims(claims)
    others = ROLES - {role}
    # A user in both groups is refused everywhere: nobody may act as both a customer and a rider.
    if role not in groups or groups & others:
        raise Forbidden(f"this action needs the {role} role")
    sub = claims.get("sub")
    if not sub:
        raise Forbidden("token has no subject")
    return sub
