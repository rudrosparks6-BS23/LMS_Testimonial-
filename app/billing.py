"""Stripe Checkout, Customer Portal and webhooks.

One rule keeps this simple: we never trust the browser redirect or the contents
of an event. Both only prompt us to ask Stripe for the customer's subscriptions.
That makes retries and out-of-order events harmless.
"""
import stripe
from flask import (Blueprint, abort, current_app, flash, redirect, render_template, request,
                   url_for)
from flask_login import current_user, login_required
from sqlalchemy.exc import IntegrityError

from .extensions import csrf, db
from .models import PLANS, PRO_STATUSES, StripeEvent, User

bp = Blueprint("billing", __name__)

HANDLED_EVENTS = {
    "checkout.session.completed",
    "customer.subscription.created",
    "customer.subscription.updated",
    "customer.subscription.deleted",
    "invoice.paid",
    "invoice.payment_failed",
}


def client():
    return stripe.StripeClient(current_app.config["STRIPE_SECRET_KEY"])


def stripe_ready():
    return bool(current_app.config["STRIPE_SECRET_KEY"] and current_app.config["STRIPE_PRICE_ID"])


def demo_mode():
    return current_app.config["DEMO_BILLING"] and not current_app.config["STRIPE_SECRET_KEY"]


def fetch_status(customer_id):
    """Ask Stripe for the subscription status that matters most for this customer."""
    subscriptions = client().v1.subscriptions.list(
        params={"customer": customer_id, "status": "all", "limit": 20}).data
    statuses = [s.status for s in subscriptions]  # newest first
    return next((s for s in statuses if s in PRO_STATUSES), statuses[0] if statuses else None)


def sync_user(user):
    user.subscription_status = fetch_status(user.stripe_customer_id)


@bp.get("/billing")
@login_required
def index():
    fullest = max((s.testimonial_count for s in current_user.spaces), default=0)
    return render_template("billing.html", plans=PLANS, stripe_ready=stripe_ready(),
                           demo=demo_mode(), space_count=len(current_user.spaces), fullest=fullest)


@bp.post("/billing/checkout")
@login_required
def checkout():
    if not stripe_ready():
        abort(404)
    if current_user.plan_key == "pro":
        return redirect(url_for("billing.index"))
    try:
        if not current_user.stripe_customer_id:
            key = f"customer-{current_user.id}-{int(current_user.created_at.timestamp())}"
            customer = client().v1.customers.create(
                params={"email": current_user.email, "name": current_user.name},
                options={"idempotency_key": key})
            current_user.stripe_customer_id = customer.id
            db.session.commit()
        session = client().v1.checkout.sessions.create(params={
            "mode": "subscription",
            "customer": current_user.stripe_customer_id,
            "line_items": [{"price": current_app.config["STRIPE_PRICE_ID"], "quantity": 1}],
            "success_url": url_for("billing.success", _external=True),
            "cancel_url": url_for("billing.index", _external=True),
        })
    except stripe.StripeError:
        current_app.logger.exception("Stripe Checkout failed")
        flash("Checkout couldn't start and you haven't been charged. Try again shortly.", "error")
        return redirect(url_for("billing.index"))
    return redirect(session.url, code=303)


@bp.get("/billing/success")
@login_required
def success():
    if stripe_ready() and current_user.stripe_customer_id:
        try:
            sync_user(current_user)
            db.session.commit()
        except stripe.StripeError:
            current_app.logger.exception("Stripe sync failed after checkout")
    if current_user.plan_key == "pro":
        flash("You're on Pro. Your new limits are active now.")
    else:
        flash("Your payment isn't confirmed yet. Reload this page in a minute.", "error")
    return redirect(url_for("billing.index"))


@bp.post("/billing/portal")
@login_required
def portal():
    if not stripe_ready() or not current_user.stripe_customer_id:
        abort(404)
    try:
        session = client().v1.billing_portal.sessions.create(params={
            "customer": current_user.stripe_customer_id,
            "return_url": url_for("billing.index", _external=True)})
    except stripe.StripeError:
        current_app.logger.exception("Stripe portal failed")
        flash("Billing management couldn't open. Try again shortly.", "error")
        return redirect(url_for("billing.index"))
    return redirect(session.url, code=303)


@bp.post("/billing/demo")
@login_required
def demo_toggle():
    """Switch plans without paying. Exists only when DEMO_BILLING=1 and no Stripe key is set."""
    if not demo_mode():
        abort(404)
    current_user.subscription_status = None if current_user.plan_key == "pro" else "active"
    db.session.commit()
    flash(f"Demo: you're now on the {current_user.plan['name']} plan. No payment was taken.")
    return redirect(url_for("billing.index"))


@bp.post("/webhooks/stripe")
@csrf.exempt
def webhook():
    secret = current_app.config["STRIPE_WEBHOOK_SECRET"]
    if not secret:
        abort(404)
    try:
        event = stripe.Webhook.construct_event(
            request.get_data(), request.headers.get("Stripe-Signature", ""), secret)
    except (ValueError, stripe.SignatureVerificationError):
        current_app.logger.warning("Rejected a Stripe webhook with a bad signature")
        return "", 400

    current_app.logger.info("Stripe event %s (%s)", event.id, event.type)
    if event.type not in HANDLED_EVENTS:
        return "", 200

    # The event id and the plan change commit together. If anything below fails,
    # both roll back, we answer 500, and Stripe retries.
    db.session.add(StripeEvent(id=event.id, type=event.type))
    try:
        db.session.flush()
    except IntegrityError:
        db.session.rollback()
        return "", 200

    customer_id = getattr(event.data.object, "customer", None)
    user = customer_id and db.session.scalar(
        db.select(User).where(User.stripe_customer_id == customer_id).with_for_update())
    if user:
        sync_user(user)
    else:
        current_app.logger.warning("Stripe event %s matches no user", event.id)
    db.session.commit()
    return "", 200
