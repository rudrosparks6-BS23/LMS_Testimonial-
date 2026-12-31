from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required, login_user, logout_user
from sqlalchemy.exc import IntegrityError

from .extensions import db, limiter
from .helpers import line, valid_email
from .models import User

bp = Blueprint("auth", __name__)


@bp.route("/register", methods=["GET", "POST"])
@limiter.limit("10 per minute", methods=["POST"])
def register():
    if current_user.is_authenticated:
        return redirect(url_for("spaces.dashboard"))
    errors = {}
    if request.method == "POST":
        name = line(request.form.get("name"), 120)
        email = line(request.form.get("email"), 256).lower()
        password = request.form.get("password", "")
        if not name:
            errors["name"] = "Enter your name."
        if not valid_email(email):
            errors["email"] = "Enter a valid email address."
        if len(password) < 8:
            errors["password"] = "Use at least 8 characters."
        if not errors:
            user = User(name=name, email=email)
            user.set_password(password)
            db.session.add(user)
            try:
                db.session.commit()
            except IntegrityError:
                db.session.rollback()
                errors["email"] = "An account with this email already exists."
            else:
                login_user(user)
                return redirect(url_for("spaces.dashboard"))
    return render_template("auth/register.html", errors=errors), 422 if errors else 200


@bp.route("/login", methods=["GET", "POST"])
@limiter.limit("10 per minute", methods=["POST"])
def login():
    if current_user.is_authenticated:
        return redirect(url_for("spaces.dashboard"))
    if request.method == "POST":
        email = line(request.form.get("email"), 256).lower()
        user = db.session.scalar(db.select(User).where(User.email == email))
        if user and user.check_password(request.form.get("password", "")):
            login_user(user)
            return redirect(url_for("spaces.dashboard"))
        flash("That email and password don't match.", "error")
        return render_template("auth/login.html"), 422
    return render_template("auth/login.html")


@bp.post("/logout")
@login_required
def logout():
    logout_user()
    return redirect(url_for("public.home"))
