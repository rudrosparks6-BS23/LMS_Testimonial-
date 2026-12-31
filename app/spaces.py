"""Everything a signed-in owner does: dashboard, spaces, inbox, embed builder."""
import re
import uuid
from datetime import datetime, time, timedelta, timezone

from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from sqlalchemy.exc import IntegrityError

from .extensions import db
from .helpers import block, delete_photo, line
from .models import EmbedConfig, Space, Testimonial, User, now
from .public import public_testimonials

bp = Blueprint("spaces", __name__)

OPTIONAL_FIELDS = {
    "company_name": "Company name",
    "social_url": "Social profile URL",
    "profile_photo": "Profile photo",
}
FILTERS = ("all", "wall", "favorites", "hidden")


@bp.before_request
@login_required
def require_login():
    pass


def get_space(public_id):
    """Fetch one of the current user's spaces, or 404."""
    return db.first_or_404(
        db.select(Space).where(Space.public_id == public_id, Space.user_id == current_user.id))


# ---------- Dashboard ----------

@bp.get("/dashboard")
def dashboard():
    days = 30 if request.args.get("days") == "30" else 7
    mine = db.select(Testimonial).join(Space).where(
        Space.user_id == current_user.id, Testimonial.deleted_at.is_(None)).subquery()
    total, respondents = db.session.execute(
        db.select(db.func.count(), db.func.count(db.distinct(db.func.lower(mine.c.email))))
        .select_from(mine)).one()

    # Days are UTC, both here and in the query.
    today = now().date()
    first = today - timedelta(days=days - 1)
    day = db.func.date(db.func.timezone(db.literal_column("'UTC'"), mine.c.submitted_at))
    counts = dict(db.session.execute(
        db.select(day, db.func.count())
        .where(mine.c.submitted_at >= datetime.combine(first, time(), timezone.utc))
        .group_by(day)).all())
    series = [(first + timedelta(days=i), counts.get(first + timedelta(days=i), 0))
              for i in range(days)]
    return render_template("dashboard.html", days=days, total=total, respondents=respondents,
                           series=series, period_total=sum(n for _, n in series),
                           peak=max(max(n for _, n in series), 1), spaces=current_user.spaces)


# ---------- Create, edit, delete ----------

def read_space_form():
    form, errors = request.form, {}
    data = {
        "name": line(form.get("name"), 120),
        "title": line(form.get("title"), 160),
        "subtitle": line(form.get("subtitle"), 300),
        "ask": block(form.get("ask"), 1000),
        "slug": line(form.get("slug"), 80).lower(),
        "rating_enabled": form.get("rating_enabled") == "on",
        "field_configuration": {},
    }
    for key, message in (("name", "Name this space."), ("title", "Add a title."),
                         ("ask", "Tell people what to write about.")):
        if not data[key]:
            errors[key] = message
    if not data["slug"]:
        base = re.sub(r"[^a-z0-9]+", "-", data["name"].lower()).strip("-")[:60] or "space"
        data["slug"] = f"{base}-{uuid.uuid4().hex[:6]}"
    elif not re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", data["slug"]):
        errors["slug"] = "Use lowercase letters, numbers and single hyphens."
    for field in OPTIONAL_FIELDS:
        choice = form.get(field)
        data["field_configuration"][field] = choice if choice in ("optional", "required") else "off"
    return data, errors


def save_space(space, data, errors):
    """Apply the form. The unique constraint, not a lookup, decides if a slug is taken."""
    for key, value in data.items():
        setattr(space, key, value)
    try:
        db.session.commit()
        return True
    except IntegrityError:
        db.session.rollback()
        errors["slug"] = "That address is taken. Try another."
        return False


@bp.route("/spaces/new", methods=["GET", "POST"])
def create():
    # Lock the owner's row so two quick requests can't both pass the limit check.
    user = db.session.get(User, current_user.id, with_for_update=request.method == "POST")
    count = db.session.scalar(
        db.select(db.func.count(Space.id)).where(Space.user_id == user.id))
    if count >= user.plan["spaces"]:
        flash(f"Your {user.plan['name']} plan includes {user.plan['spaces']} spaces, "
              "and you've used them all.", "error")
        return redirect(url_for("billing.index"))
    data, errors = {}, {}
    if request.method == "POST":
        data, errors = read_space_form()
        if not errors:
            space = Space(user_id=user.id, embed=EmbedConfig())
            db.session.add(space)
            with db.session.no_autoflush:
                saved = save_space(space, data, errors)
            if saved:
                return redirect(url_for("spaces.created", public_id=space.public_id))
    return render_template("spaces/form.html", space=None, data=data, errors=errors,
                           fields=OPTIONAL_FIELDS), 422 if errors else 200


@bp.get("/spaces/<public_id>/created")
def created(public_id):
    return render_template("spaces/created.html", space=get_space(public_id))


@bp.route("/spaces/<public_id>/edit", methods=["GET", "POST"])
def edit(public_id):
    space = get_space(public_id)
    data = {key: getattr(space, key) for key in (
        "name", "title", "subtitle", "ask", "slug", "rating_enabled", "field_configuration")}
    errors = {}
    if request.method == "POST":
        data, errors = read_space_form()
        if not errors and save_space(space, data, errors):
            flash("Changes saved.")
            return redirect(url_for("spaces.inbox", public_id=public_id))
    return render_template("spaces/form.html", space=space, data=data, errors=errors,
                           fields=OPTIONAL_FIELDS), 422 if errors else 200


@bp.post("/spaces/<public_id>/delete")
def delete(public_id):
    space = get_space(public_id)
    photos = [t.profile_photo_path for t in space.testimonials]
    db.session.delete(space)
    db.session.commit()
    for photo in photos:
        delete_photo(photo)
    flash("Space deleted.")
    return redirect(url_for("spaces.dashboard"))


# ---------- Inbox ----------

@bp.get("/spaces/<public_id>/inbox")
def inbox(public_id):
    space = get_space(public_id)
    active = request.args.get("show")
    active = active if active in FILTERS else "all"
    query = db.select(Testimonial).where(
        Testimonial.space_id == space.id, Testimonial.deleted_at.is_(None))
    if active == "wall":
        query = query.where(Testimonial.is_wall_of_love)
    elif active == "favorites":
        query = query.where(Testimonial.is_favorite)
    elif active == "hidden":
        query = query.where(Testimonial.is_hidden)
    page = db.paginate(query.order_by(Testimonial.submitted_at.desc(), Testimonial.id.desc()),
                       per_page=20, error_out=False)
    return render_template("spaces/inbox.html", space=space, page=page, active=active,
                           filters=FILTERS)


@bp.post("/testimonials/<int:testimonial_id>/<action>")
def testimonial_action(testimonial_id, action):
    item = db.first_or_404(
        db.select(Testimonial).join(Space).where(
            Testimonial.id == testimonial_id, Testimonial.deleted_at.is_(None),
            Space.user_id == current_user.id))
    if action == "favorite":
        item.is_favorite = not item.is_favorite
    elif action == "hide":
        item.is_hidden = not item.is_hidden
    elif action == "wall":
        if not item.consent_given and not item.is_wall_of_love:
            flash("This person didn't agree to public display, so it can't go on the wall.", "error")
        else:
            item.is_wall_of_love = not item.is_wall_of_love
    elif action == "edit":
        text = block(request.form.get("testimonial"), 5000)
        if text:
            item.testimonial = text
            flash("Testimonial saved.")
        else:
            flash("A testimonial can't be empty.", "error")
    elif action == "delete":
        item.deleted_at = now()
        flash("Testimonial deleted.")
    else:
        abort(404)
    db.session.commit()
    show = request.form.get("show")
    return redirect(url_for("spaces.inbox", public_id=item.space.public_id,
                            show=show if show in FILTERS[1:] else None,
                            page=request.form.get("page", 1, type=int)))


# ---------- Embed builder ----------

def read_embed_options(source):
    """Validate embed settings from the saved form or the live preview's query string."""
    color = source.get("background_color", "")
    return {
        "layout": "carousel" if source.get("layout") == "carousel" else "masonry",
        "dark_mode": source.get("dark_mode") == "on",
        "animation_enabled": source.get("animation_enabled") == "on",
        "background_color": color if re.fullmatch(r"#[0-9a-fA-F]{6}", color) else "#ffffff",
        "item_limit": min(max(source.get("item_limit", 12, type=int), 1), 50),
        "display_options": {k: source.get(f"show_{k}") == "on" for k in ("rating", "photo", "company")},
    }


@bp.route("/spaces/<public_id>/embed", methods=["GET", "POST"])
def embed(public_id):
    space = get_space(public_id)
    if request.method == "POST":
        for key, value in read_embed_options(request.form).items():
            setattr(space.embed, key, value)
        db.session.commit()
        flash("Embed saved. Sites using it now show these settings.")
        return redirect(url_for("spaces.embed", public_id=public_id))
    return render_template("spaces/embed.html", space=space, config=space.embed)


@bp.get("/spaces/<public_id>/embed/preview")
def embed_preview(public_id):
    space = get_space(public_id)
    config = read_embed_options(request.args)
    return render_template("public/embed.html", config=config, preview=True,
                           items=public_testimonials(space, config["item_limit"]))
