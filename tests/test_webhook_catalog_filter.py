"""Signed HTTP deliveries exercise the catalog gate without real payments/DB."""
from copy import deepcopy
import hashlib
import hmac
import json
import time
from unittest.mock import Mock, patch

import pytest
from tornado.testing import AsyncHTTPTestCase
from tornado.web import Application

import stripe_event_scope as scope
import stripe_webhook as webhook

ANNUAL = "price_catalog_annual_test"
MONTHLY = "price_catalog_monthly_test"
IDENTITY = "a" * 64
SECRET = "whsec_catalog_unit_test"


def event(kind="customer.subscription.updated", price=ANNUAL):
    obj = {
        "id": "sub_catalog_test", "customer": "cus_catalog_test", "status": "active",
        "items": {"data": [{"price": {"id": price, "product": "prod_catalog_test"}}]},
    }
    if kind == "checkout.session.completed":
        obj.update(
            id="cs_catalog_test", mode="subscription", status="complete", livemode=True,
            client_reference_id=IDENTITY,
            metadata={"app": "soxlpro", "price_id": price, "user_identity": IDENTITY,
                      "attempt_id": "attempt_catalog_test"},
            subscription={"id": "sub_catalog_test", "customer": "cus_catalog_test",
                          "status": "active"},
        )
        obj["line_items"] = obj.pop("items")
    elif kind == "invoice.payment_failed":
        obj.update(id="in_catalog_test", subscription="sub_catalog_test")
        obj["lines"] = obj.pop("items")
    return {"id": "evt_catalog_test", "type": kind, "livemode": True,
            "created": 100, "data": {"object": obj}}


@pytest.fixture(autouse=True)
def prices(monkeypatch):
    monkeypatch.setenv("STRIPE_PRICE_ID", ANNUAL)
    monkeypatch.setenv("STRIPE_PRICE_ID_MONTHLY_SUBSCRIPTION", MONTHLY)


@pytest.mark.parametrize("kind", sorted(scope.EVENTS))
@pytest.mark.parametrize("price", [ANNUAL, MONTHLY])
def test_both_offers_pass_catalog_filter(kind, price):
    assert scope.potential_app_event(event(kind, price))


@pytest.mark.parametrize("kind", sorted(scope.EVENTS))
def test_other_prices_are_ignored_before_database_even_for_known_app_metadata(kind):
    payload = event(kind, "price_foreign_test")
    payload["data"]["object"].setdefault("metadata", {}).update(
        app="soxlpro", price_id=ANNUAL, user_identity=IDENTITY,
    )
    with patch.object(webhook.db, "get_conn", side_effect=AssertionError("DB reached")):
        assert webhook.persist_event(payload) is False
    cur, client = Mock(), Mock()
    webhook.process_event(cur, payload, client)
    assert not cur.mock_calls
    assert not client.mock_calls


def test_new_invoice_pricing_shape_and_expanded_product_ids():
    payload = event("invoice.payment_failed", MONTHLY)
    payload["data"]["object"]["lines"] = {"data": [{
        "pricing": {"type": "price_details", "price_details": {
            "price": MONTHLY, "product": {"id": "prod_monthly_test"},
        }},
    }]}
    assert scope.potential_app_event(payload)
    payload["data"]["object"]["lines"]["data"][0]["pricing"]["price_details"]["price"] = "price_foreign"
    assert not scope.potential_app_event(payload)


def test_unassociated_product_cannot_use_our_metadata_to_reach_storage():
    payload = event("checkout.session.completed")
    payload["data"]["object"].pop("line_items")
    payload["data"]["object"]["product"] = "prod_foreign_test"
    with patch.object(webhook.db, "get_conn", side_effect=AssertionError("DB reached")):
        assert webhook.persist_event(payload) is False


def test_mixed_other_app_line_items_do_not_change_our_access():
    payload = event()
    payload["data"]["object"]["items"]["data"].append({
        "price": {"id": "price_foreign", "product": "prod_foreign"},
    })
    assert not scope.potential_app_event(payload)


def test_previous_price_is_not_mistaken_for_current_subscription_price():
    payload = event(price=MONTHLY)
    payload["data"]["previous_attributes"] = {
        "items": {"data": [{"price": {"id": "price_previous_foreign"}}]},
    }
    assert scope.potential_app_event(payload)


def test_monthly_checkout_matches_only_its_reserved_monthly_price():
    cur = Mock()
    cur.fetchone.return_value = (1,)
    assert scope.belongs_to_app(cur, event("checkout.session.completed", MONTHLY))
    assert cur.execute.call_args.args[1] == (
        IDENTITY, MONTHLY, "cs_catalog_test", "attempt_catalog_test",
    )


def test_monthly_verified_checkout_still_reaches_subscription_fulfillment():
    payload = event("checkout.session.completed", MONTHLY)
    cur, client = Mock(), Mock()
    cur.fetchone.return_value = (1,)
    client.v1.checkout.sessions.retrieve.return_value = deepcopy(payload["data"]["object"])
    webhook.process_event(cur, payload, client)
    assert any("SET checkout_verified=true" in call.args[0]
               for call in cur.execute.call_args_list)


def test_owned_checkout_still_requires_the_exact_reserved_offer():
    payload = event("checkout.session.completed", MONTHLY)
    payload["data"]["object"]["line_items"]["data"][0]["price"]["id"] = ANNUAL
    cur, client = Mock(), Mock()
    cur.fetchone.return_value = (1,)
    client.v1.checkout.sessions.retrieve.return_value = deepcopy(payload["data"]["object"])
    with pytest.raises(ValueError, match="Checkout price mismatch"):
        webhook.process_event(cur, payload, client)
    assert not any("INSERT" in call.args[0] or "UPDATE" in call.args[0]
                   for call in cur.execute.call_args_list)


class CatalogReceiverTests(AsyncHTTPTestCase):
    def get_app(self):
        return Application([(r"/api/stripe/webhook", webhook.StripeWebhook)])

    def send_event(self, payload, valid_signature=True):
        body = json.dumps(payload).encode()
        stamp = str(int(time.time()))
        signature = hmac.new(SECRET.encode(), stamp.encode() + b"." + body,
                             hashlib.sha256).hexdigest()
        return self.fetch("/api/stripe/webhook", method="POST", body=body, headers={
            "Stripe-Signature": f"t={stamp},v1={signature if valid_signature else 'invalid'}",
        })

    def test_signed_foreign_prices_and_products_return_200_without_any_storage(self):
        with patch.dict("os.environ", {"STRIPE_WEBHOOK_SECRET": SECRET}), \
                patch.object(webhook, "persist_event", side_effect=AssertionError("Storage reached")):
            for kind in sorted(scope.EVENTS):
                response = self.send_event(event(kind, "price_foreign"))
                assert response.code == 200
                assert json.loads(response.body)["ignored"] is True
            product_only = event()
            product_only["data"]["object"].pop("items")
            product_only["data"]["object"]["product"] = "prod_foreign"
            assert self.send_event(product_only).code == 200

    def test_invalid_signature_is_rejected_even_for_foreign_catalog(self):
        with patch.dict("os.environ", {"STRIPE_WEBHOOK_SECRET": SECRET}), \
                patch.object(webhook, "persist_event") as save:
            response = self.send_event(event(price="price_foreign"), valid_signature=False)
        assert response.code == 400
        save.assert_not_called()

    def test_real_annual_and_monthly_persistence_failures_remain_retryable(self):
        with patch.dict("os.environ", {"STRIPE_WEBHOOK_SECRET": SECRET}), \
                patch.object(webhook.db, "get_conn", side_effect=RuntimeError("DB down")):
            for price in (ANNUAL, MONTHLY):
                response = self.send_event(event("checkout.session.completed", price))
                assert response.code == 503
                assert json.loads(response.body)["error"] == "Please retry delivery"
