"""Recognize this app's purchases before queuing or applying Stripe events.

An unknown ID is ignored. A failed ownership lookup is not proof that an ID is
unknown: allow that failure to propagate so a real purchase is not lost.
"""
from collections.abc import Mapping
import os
import re

EVENTS = {
    "checkout.session.completed", "customer.subscription.updated",
    "customer.subscription.deleted", "invoice.payment_failed",
}


def _id(value):
    value = value.get("id") if isinstance(value, Mapping) else value
    return value if isinstance(value, str) and value else None


def _subscription_id(kind, obj):
    if kind.startswith("customer.subscription."):
        return _id(obj.get("id"))
    parent = obj.get("parent")
    details = parent.get("subscription_details") if isinstance(parent, Mapping) else None
    return _id(obj.get("subscription") or (
        details.get("subscription") if isinstance(details, Mapping) else None
    ))


def event_object(event):
    data = event.get("data") or {}
    obj = data.get("object") if isinstance(data, Mapping) else None
    return obj if isinstance(obj, Mapping) else {}


def configured_price_ids():
    """Both existing offers belong to this app; never substitute catalog prices."""
    return {
        value.strip()
        for name in ("STRIPE_PRICE_ID", "STRIPE_PRICE_ID_MONTHLY_SUBSCRIPTION")
        if (value := os.environ.get(name, "")).strip()
    }


def event_catalog_ids(event):
    """Read actual line prices across Checkout, subscriptions and invoice versions.

    Previous attributes are deliberately excluded: a previous subscription price
    is not the price of the current delivery. Product relationships come from
    the signed Stripe Price/Plan object or invoice price-details structure.
    """
    prices, products, relationships = set(), set(), {}

    def pair(price, product=None):
        price_id = _id(price)
        if isinstance(price, Mapping):
            product = price.get("product") or product
        product_id = _id(product)
        if price_id:
            prices.add(price_id)
        if product_id:
            products.add(product_id)
            if price_id:
                relationships.setdefault(price_id, set()).add(product_id)

    def visit(node):
        if isinstance(node, list):
            for item in node:
                visit(item)
            return
        if not isinstance(node, Mapping):
            return
        for key in ("price", "plan"):
            if node.get(key):
                pair(node[key], node.get("product"))
        if node.get("price_id"):
            pair(node["price_id"], node.get("product_id") or node.get("product"))
        if node.get("product"):
            products.add(_id(node["product"]))
        if node.get("product_id"):
            products.add(_id(node["product_id"]))
        for key in ("items", "line_items", "lines", "data", "pricing", "price_details"):
            if key in node:
                visit(node[key])

    obj = event_object(event)
    visit(obj)
    meta = obj.get("metadata") or {}
    if isinstance(meta, Mapping):
        if _id(meta.get("price_id")):
            prices.add(meta["price_id"])
        if _id(meta.get("product_id")):
            products.add(meta["product_id"])
    products.discard(None)
    return prices, products, relationships


def catalog_matches_app(event):
    """No database or Stripe requests for explicitly unrelated catalog objects."""
    prices, products, relationships = event_catalog_ids(event)
    allowed = configured_price_ids()
    if prices and allowed and not prices.issubset(allowed):
        return False
    if products:
        # A Stripe Price's product is immutable. A signed, allowed Price linked
        # to a product proves that relationship without a provider lookup.
        linked = set().union(*(relationships.get(price, set()) for price in allowed))
        if not products.issubset(linked):
            return False
    # Older/thin events may contain no catalog fields. Retain the existing
    # local checkout/subscription ownership proof for those deliveries.
    return True


def checkout_price_id(obj):
    meta = obj.get("metadata") or {}
    declared = meta.get("price_id") if isinstance(meta, Mapping) else None
    if declared:
        return declared
    # Preserve older server-reserved annual checkouts without price metadata.
    return os.environ.get("STRIPE_PRICE_ID")


def potential_app_event(event):
    """Reject irrelevant types, test events and explicit foreign metadata without I/O."""
    if event.get("type") not in EVENTS or event.get("livemode") is not True:
        return False
    obj = event_object(event)
    meta = obj.get("metadata") or {}
    if not isinstance(meta, Mapping):
        return False
    if meta.get("app") not in (None, "", "soxlpro"):
        return False
    if not catalog_matches_app(event):
        return False
    identity = meta.get("user_identity")
    if identity is not None and (
        not isinstance(identity, str) or not re.fullmatch(r"[a-f0-9]{64}", identity)
    ):
        return False
    if event["type"] == "checkout.session.completed":
        if (meta.get("app") != "soxlpro" or not _id(obj.get("id"))
                or not isinstance(identity, str)
                or not re.fullmatch(r"[a-f0-9]{64}", identity)):
            return False
    elif not _id(obj.get("customer")) or not _subscription_id(event["type"], obj):
        return False
    return True


def belongs_to_app(cur, event):
    """Use reserved checkouts or verified subscription/account links, never email alone."""
    if not potential_app_event(event):
        return False
    obj = event_object(event)
    kind = event["type"]
    if kind == "checkout.session.completed":
        price = checkout_price_id(obj)
        if not price or price not in configured_price_ids():
            raise RuntimeError("STRIPE_PRICE_ID is not configured")
        meta = obj["metadata"]
        # A first purchase may introduce a new Stripe customer. The existing,
        # server-bound attempt is its ownership proof, including the attach race.
        cur.execute(
            """SELECT 1 FROM purchase_checkouts
            WHERE user_identity_hash=%s AND price_id=%s
            AND (stripe_session_id=%s OR
                 (stripe_session_id IS NULL AND attempt_id=%s))
            LIMIT 1""",
            (meta["user_identity"], price,
             obj["id"], meta.get("attempt_id")),
        )
    else:
        subscription = _subscription_id(kind, obj)
        if not subscription:
            return False
        cur.execute(
            """SELECT 1 FROM billing_webhook_subscriptions s
            JOIN billing_webhook_accounts a ON a.customer_id=s.customer_id
            WHERE s.subscription_id=%s AND a.customer_id=%s
            AND s.checkout_verified
            AND a.user_identity_hash IS NOT NULL AND a.user_identity_hash<>''
            AND a.user_identity_hash=COALESCE(%s,a.user_identity_hash)
            LIMIT 1""",
            (subscription, _id(obj["customer"]), (obj.get("metadata") or {}).get("user_identity")),
        )
    return cur.fetchone() is not None
