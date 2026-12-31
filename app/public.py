"""Pages that need no login: landing page, collection form, embed."""
from flask import (Blueprint, abort, current_app, g, redirect, render_template, request,
                   send_from_directory, url_for)
from flask_login import current_user

from .extensions import db, limiter
from .helpers import PHOTOS_AVAILABLE, block, line, save_photo, send_email, valid_email, valid_url
from .models import Space, Testimonial

bp = Blueprint("public", __name__)


@bp.get("/")
def home():
    if current_user.is_authenticated:
        return redirect(url_for("spaces.dashboard"))
    return render_template("public/home.html")


@bp.get("/media/<filename>")
def media(filename):
    return send_from_directory(current_app.config["UPLOAD_DIR"], filename, max_age=86400)


def read_submission(space):
    form, errors = request.form, {}
    fields = space.field_configuration
    data = {
        "name": line(form.get("name"), 120),
        "email": line(form.get("email"), 256).lower(),
        "testimonial": block(form.get("testimonial"), 5000),
        "consent_given": form.get("consent") == "on",
    }
    if not data["name"]:
        errors["name"] = "Enter your name."
    if not valid_email(data["email"]):
        errors["email"] = "Enter a valid email address."
    if not data["testimonial"]:
        errors["testimonial"] = "Write a few words first."
    if space.rating_enabled:
        data["rating"] = form.get("rating", type=int)
        if data["rating"] not in range(1, 6):
            errors["rating"] = "Choose a rating from 1 to 5."
    if fields.get("company_name", "off") != "off":
        data["company_name"] = line(form.get("company_name"), 120) or None
        if fields["company_name"] == "required" and not data["company_name"]:
            errors["company_name"] = "Enter your company name."
    if fields.get("social_url", "off") != "off":
        url = line(form.get("social_url"), 501)
        data["social_url"] = url or None
        if url and (len(url) > 500 or not valid_url(url)):
            errors["social_url"] = "Enter a full link that starts with https://"
        elif not url and fields["social_url"] == "required":
            errors["social_url"] = "Add a link to your profile."
    if PHOTOS_AVAILABLE and fields.get("profile_photo", "off") != "off":
        upload = request.files.get("profile_photo")
        if upload and upload.filename:
            if not errors:  # don't store a file for a submission that will be rejected
                try:
                    data["profile_photo_path"] = save_photo(upload)
                except ValueError as error:
                    errors["profile_photo"] = str(error)
        elif fields["profile_photo"] == "required":
            errors["profile_photo"] = "Add a photo."
    return data, errors


@bp.route("/s/<slug>", methods=["GET", "POST"])
@limiter.limit("5 per minute; 30 per hour", methods=["POST"])
def collect(slug):
    # On submit, lock the space row so simultaneous posts can't exceed the plan limit.
    query = db.select(Space).where(Space.slug == slug)
    if request.method == "POST":
        query = query.with_for_update()
    space = db.first_or_404(query)
    if space.is_full:
        return render_template("public/collect.html", space=space, closed=True, errors={}), (
            403 if request.method == "POST" else 200)
    errors = {}
    if request.method == "POST":
        if request.form.get("website"):  # honeypot: people never see this field
            return redirect(url_for("public.thanks", slug=slug))
        data, errors = read_submission(space)
        if not errors:
            item = Testimonial(space_id=space.id, **data)
            db.session.add(item)
            db.session.commit()
            preview = item.testimonial[:200] + ("…" if len(item.testimonial) > 200 else "")
            send_email(space.owner.email, f"New testimonial for {space.name}",
                       f"{item.name} left a testimonial in {space.name}:\n\n{preview}\n\n"
                       f"Read it in your inbox:\n"
                       f"{url_for('spaces.inbox', public_id=space.public_id, _external=True)}")
            return redirect(url_for("public.thanks", slug=slug))
    return render_template("public/collect.html", space=space, closed=False,
                           errors=errors), 422 if errors else 200


@bp.get("/s/<slug>/thanks")
def thanks(slug):
    space = db.first_or_404(db.select(Space).where(Space.slug == slug))
    return render_template("public/thanks.html", space=space)


# ---------- Embed ----------

def public_testimonials(space, limit):
    """The only query that feeds an embed. All four publishing rules live here.

    It selects named columns, so an email address can't reach the template.
    """
    t = Testimonial
    return db.session.execute(
        db.select(t.name, t.company_name, t.profile_photo_path, t.testimonial, t.rating)
        .where(t.space_id == space.id, t.consent_given, t.is_wall_of_love,
               ~t.is_hidden, t.deleted_at.is_(None))
        .order_by(t.is_favorite.desc(), t.submitted_at.desc(), t.id.desc())
        .limit(limit)).all()


@bp.get("/embed/<public_id>")
def embed(public_id):
    space = db.session.scalar(db.select(Space).where(Space.public_id == public_id))
    if not space:
        abort(404)
    g.embeddable = True
    return render_template("public/embed.html", config=space.embed, preview=False,
                           items=public_testimonials(space, space.embed.item_limit))


@bp.get("/embed.js")
def embed_script():
    return send_from_directory(current_app.static_folder, "embed.js", max_age=3600)
