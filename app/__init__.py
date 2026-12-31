"""Application factory."""
import logging
import os

from dotenv import load_dotenv
from flask import Flask, g, render_template
from flask_wtf.csrf import CSRFError

from .extensions import csrf, db, limiter, login_manager


def database_url(url):
    """Make plain postgres URLs use pg8000, a pure-Python driver.

    It has no compiled files, so it also runs where a policy blocks unapproved DLLs.
    """
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            return "postgresql+pg8000://" + url[len(prefix):]
    return url


def create_app(overrides=None):
    load_dotenv()
    app = Flask(__name__)
    env = os.environ.get
    app.config.update(
        SECRET_KEY=env("SECRET_KEY"),
        SQLALCHEMY_DATABASE_URI=env("DATABASE_URL", "postgresql://localhost/goodword"),
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=env("SECURE_COOKIES") == "1",
        MAX_CONTENT_LENGTH=5 * 1024 * 1024,
        UPLOAD_DIR=os.path.join(app.instance_path, "uploads"),
        DEMO_BILLING=env("DEMO_BILLING") == "1",
        STRIPE_SECRET_KEY=env("STRIPE_SECRET_KEY"),
        STRIPE_PRICE_ID=env("STRIPE_PRICE_ID"),
        STRIPE_WEBHOOK_SECRET=env("STRIPE_WEBHOOK_SECRET"),
        SMTP_HOST=env("SMTP_HOST"),
        SMTP_PORT=int(env("SMTP_PORT") or 587),
        SMTP_USER=env("SMTP_USER"),
        SMTP_PASSWORD=env("SMTP_PASSWORD"),
        MAIL_FROM=env("MAIL_FROM", "Project Testimonial <hello@example.com>"),
    )
    app.config.update(overrides or {})
    app.config["SQLALCHEMY_DATABASE_URI"] = database_url(app.config["SQLALCHEMY_DATABASE_URI"])
    if not app.config["SECRET_KEY"]:
        raise RuntimeError("SECRET_KEY is not set. Copy .env.example to .env first.")

    app.logger.setLevel(logging.INFO)
    os.makedirs(app.config["UPLOAD_DIR"], exist_ok=True)
    for extension in (db, csrf, login_manager, limiter):
        extension.init_app(app)

    from . import auth, billing, cli, helpers, public, spaces

    app.jinja_env.globals["photos_available"] = helpers.PHOTOS_AVAILABLE
    if not helpers.PHOTOS_AVAILABLE:
        app.logger.warning("Pillow could not be loaded, so profile photo uploads are off.")

    for module in (auth, billing, public, spaces):
        app.register_blueprint(module.bp)
    cli.register(app)
    register_errors(app)

    @app.template_filter("day")
    def day(value, year=False):
        # strftime's "%-d" isn't available on Windows, so build the day number here.
        return f"{value.day} {value:%b %Y}" if year else f"{value.day} {value:%b}"

    @app.after_request
    def security_headers(response):
        response.headers["X-Content-Type-Options"] = "nosniff"
        if not g.get("embeddable"):  # only the public embed may be framed elsewhere
            response.headers["X-Frame-Options"] = "SAMEORIGIN"
        return response

    return app


def register_errors(app):
    def page(title, message, code):
        return render_template("error.html", title=title, message=message), code

    app.register_error_handler(404, lambda e: page(
        "This page isn't available", "The link may be wrong, or the page may have been removed.", 404))
    app.register_error_handler(413, lambda e: page(
        "That file is too large", "Go back and choose a photo smaller than 5 MB.", 413))
    app.register_error_handler(429, lambda e: page(
        "Too many attempts", "Wait a minute, then try again.", 429))
    app.register_error_handler(CSRFError, lambda e: page(
        "This form expired", "Go back, reload the page and send it again.", 400))
