"""Input cleaning, photo storage and email."""
import os
import re
import smtplib
import threading
import uuid
from email.message import EmailMessage
from urllib.parse import urlsplit

from flask import current_app

try:
    from PIL import Image, ImageOps
    PHOTOS_AVAILABLE = True
except ImportError:  # Pillow is compiled, so some work laptops block it
    PHOTOS_AVAILABLE = False

EMAIL_RE = re.compile(r"^[^@\s<>]+@[^@\s<>]+\.[^@\s<>]+$")


def line(value, limit):
    """One-line text: whitespace collapsed, control characters gone, length capped."""
    return " ".join((value or "").replace("\x00", "").split())[:limit]


def block(value, limit):
    """Multi-line text. HTML is kept as plain text; Jinja escapes it on output."""
    return (value or "").replace("\x00", "").replace("\r\n", "\n").strip()[:limit]


def valid_email(value):
    return len(value) <= 255 and bool(EMAIL_RE.match(value))


def valid_url(value):
    try:
        parts = urlsplit(value)
    except ValueError:
        return False
    return parts.scheme in ("http", "https") and bool(parts.netloc)


def save_photo(upload):
    """Re-encode an uploaded image as a small WebP. Raises ValueError if it isn't one."""
    try:
        image = Image.open(upload.stream, formats=("JPEG", "PNG", "WEBP"))
        if image.width * image.height > 40_000_000:
            raise ValueError("too many pixels")
        image = ImageOps.fit(ImageOps.exif_transpose(image).convert("RGB"), (240, 240))
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError) as error:
        raise ValueError("Choose a JPG, PNG or WebP photo.") from error
    filename = f"{uuid.uuid4().hex}.webp"
    image.save(os.path.join(current_app.config["UPLOAD_DIR"], filename), "WEBP")
    return filename


def delete_photo(filename):
    if filename:
        try:
            os.remove(os.path.join(current_app.config["UPLOAD_DIR"], filename))
        except FileNotFoundError:
            pass


def send_email(to, subject, body):
    app = current_app._get_current_object()
    config = app.config
    if not config["SMTP_HOST"]:
        app.logger.info("Email (SMTP not configured)\nTo: %s\nSubject: %s\n\n%s", to, subject, body)
        return
    message = EmailMessage()
    message["From"], message["To"], message["Subject"] = config["MAIL_FROM"], to, subject
    message.set_content(body)

    def deliver():
        try:
            with smtplib.SMTP(config["SMTP_HOST"], config["SMTP_PORT"], timeout=15) as smtp:
                smtp.starttls()
                if config["SMTP_USER"]:
                    smtp.login(config["SMTP_USER"], config["SMTP_PASSWORD"])
                smtp.send_message(message)
        except Exception:
            app.logger.exception("Could not send email")

    # A thread keeps the respondent from waiting on SMTP; use a real queue in production.
    threading.Thread(target=deliver, daemon=True).start()
