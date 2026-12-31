import hashlib
import hmac
import json
import time
from types import SimpleNamespace

import pytest

from app import billing
from app.extensions import db
from app.models import StripeEvent, User


def send(client, event_id="evt_1", type="customer.subscription.updated", secret="whsec_test"):
    body = json.dumps({"id": event_id, "object": "event", "type": type,
                       "data": {"object": {"id": "sub_1", "object": "subscription", "customer": "cus_1"}}})
    stamp = int(time.time())
    signature = hmac.new(secret.encode(), f"{stamp}.{body}".encode(), hashlib.sha256).hexdigest()
    return client.post("/webhooks/stripe", data=body,
                       headers={"Stripe-Signature": f"t={stamp},v1={signature}"})


def status(app):
    with app.app_context():
        return db.session.scalar(db.select(User.subscription_status))


@pytest.fixture
def stripe_says(monkeypatch):
    calls = []

    def _set(value):
        def fetch(customer_id):
            calls.append(customer_id)
            if isinstance(value, Exception):
                raise value
            return value
        monkeypatch.setattr(billing, "fetch_status", fetch)
        return calls
    return _set


@pytest.mark.parametrize("event_type", sorted(billing.HANDLED_EVENTS))
def test_events_sync_from_stripe(app, client, make, stripe_says, event_type):
    make.user(stripe_customer_id="cus_1")
    stripe_says("active")
    assert send(client, type=event_type).status_code == 200
    assert status(app) == "active"


def test_bad_signature_is_rejected(app, client, make, stripe_says):
    make.user(stripe_customer_id="cus_1")
    stripe_says("active")
    assert send(client, secret="wrong").status_code == 400
    assert status(app) is None


def test_repeat_delivery_is_ignored(client, make, stripe_says):
    make.user(stripe_customer_id="cus_1")
    calls = stripe_says("active")
    assert [send(client).status_code for _ in range(2)] == [200, 200]
    assert calls == ["cus_1"]


def test_failed_event_can_be_retried(app, client, make, stripe_says):
    make.user(stripe_customer_id="cus_1")
    stripe_says(RuntimeError("Stripe is down"))
    app.config["PROPAGATE_EXCEPTIONS"] = False
    try:
        assert send(client).status_code == 500
    finally:
        app.config["PROPAGATE_EXCEPTIONS"] = None
    with app.app_context():
        assert db.session.get(StripeEvent, "evt_1") is None
    stripe_says("active")
    assert send(client).status_code == 200
    assert status(app) == "active"


def test_success_redirect_alone_does_not_upgrade(app, make, login, stripe_says):
    make.user(stripe_customer_id="cus_1")
    stripe_says("incomplete")
    page = login().get("/billing/success", follow_redirects=True)
    assert "isn&#39;t confirmed yet" in page.text or "isn't confirmed yet" in page.text
    assert "You're on <strong>Free</strong>" in page.text


def test_checkout_redirects_to_stripe(app, make, login, monkeypatch):
    make.user()
    seen = {}
    fake = SimpleNamespace(v1=SimpleNamespace(
        customers=SimpleNamespace(create=lambda **kw: SimpleNamespace(id="cus_new")),
        checkout=SimpleNamespace(sessions=SimpleNamespace(
            create=lambda params: seen.update(params) or SimpleNamespace(url="https://checkout.stripe.test/x")))))
    monkeypatch.setattr(billing, "client", lambda: fake)
    response = login().post("/billing/checkout")
    assert response.location == "https://checkout.stripe.test/x"
    assert seen["customer"] == "cus_new" and seen["mode"] == "subscription"


def test_demo_upgrade_is_off_when_stripe_is_configured(app, make, login):
    make.user()
    assert login().post("/billing/demo").status_code == 404
    assert status(app) is None
