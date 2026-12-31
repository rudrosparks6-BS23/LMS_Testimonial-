import io
from datetime import timedelta

import pytest

from app.extensions import db, limiter
from app.helpers import PHOTOS_AVAILABLE
from app.models import Space, Testimonial, User, now

SPACE = {"name": "Clients", "title": "Tell us", "ask": "How was it?", "rating_enabled": "on"}
ENTRY = {"name": "Ann", "email": "ann@secret.com", "testimonial": "Great", "rating": "5", "consent": "on"}


def count(app, model):
    with app.app_context():
        return db.session.scalar(db.select(db.func.count()).select_from(model))


def first(app, model):
    with app.app_context():
        return db.session.scalar(db.select(model))


# ---------- Accounts ----------

def test_register_create_space_collect_publish_embed(app, client):
    """The whole product in one pass."""
    client.post("/register", data={"name": "Jo", "email": "Jo@Example.com", "password": "password1"})
    response = client.post("/spaces/new", data=SPACE)
    assert response.location.endswith("/created")
    space = first(app, Space)
    assert space.slug in client.get(response.location).text

    visitor = app.test_client()
    assert "How was it?" in visitor.get(f"/s/{space.slug}").text
    assert visitor.post(f"/s/{space.slug}", data=ENTRY).location.endswith("/thanks")
    assert "ann@secret.com" in client.get(f"/spaces/{space.public_id}/inbox").text

    assert "Great" not in visitor.get(f"/embed/{space.public_id}").text
    client.post(f"/testimonials/{first(app, Testimonial).id}/wall")
    embed = visitor.get(f"/embed/{space.public_id}")
    assert "Great" in embed.text and "ann@secret.com" not in embed.text
    assert "X-Frame-Options" not in embed.headers


def test_dashboard_needs_login(client):
    assert "/login" in client.get("/dashboard").location


def test_duplicate_email_and_wrong_password(client, make):
    make.user()
    assert client.post("/register", data={"name": "X", "email": "owner@example.com",
                                          "password": "password1"}).status_code == 422
    assert client.post("/login", data={"email": "owner@example.com", "password": "nope"}).status_code == 422


def test_other_owners_get_404(make, login):
    space = make.space(make.user())
    item = make.testimonial(space)
    make.user("other@example.com")
    other = login("other@example.com")
    for page in ("inbox", "embed", "embed/preview", "edit", "created"):
        assert other.get(f"/spaces/pub-acme/{page}").status_code == 404
    assert other.post("/spaces/pub-acme/delete").status_code == 404
    assert other.post(f"/testimonials/{item}/delete").status_code == 404


# ---------- Collection form ----------

@pytest.mark.parametrize("change", [
    {"name": ""}, {"email": "nope"}, {"testimonial": " "}, {"rating": ""}, {"rating": "6"},
    {"company_name": ""}, {"social_url": "javascript:alert(1)"},
])
def test_submission_validation(app, client, make, change):
    make.space(make.user(), field_configuration={"company_name": "required", "social_url": "optional"})
    data = {**ENTRY, "company_name": "Acme", **change}
    assert client.post("/s/acme", data=data).status_code == 422
    assert count(app, Testimonial) == 0


def test_honeypot_discards_silently(app, client, make):
    make.space(make.user())
    assert client.post("/s/acme", data={**ENTRY, "website": "spam"}).status_code == 302
    assert count(app, Testimonial) == 0


def test_rate_limit(client, make):
    make.space(make.user())
    limiter.enabled = True
    limiter.reset()
    codes = [client.post("/s/acme", data=ENTRY).status_code for _ in range(6)]
    assert codes == [302] * 5 + [429]


@pytest.mark.skipif(not PHOTOS_AVAILABLE, reason="Pillow can't be loaded here")
def test_photo_is_checked_and_reencoded(app, client, make):
    from PIL import Image
    make.space(make.user(), field_configuration={"profile_photo": "optional"})
    fake = {**ENTRY, "profile_photo": (io.BytesIO(b"<svg onload=alert(1)>"), "me.png")}
    assert client.post("/s/acme", data=fake).status_code == 422
    picture = io.BytesIO()
    Image.new("RGB", (600, 400), "red").save(picture, "PNG")
    picture.seek(0)
    assert client.post("/s/acme", data={**ENTRY, "profile_photo": (picture, "me.png")}).status_code == 302
    photo = client.get("/media/" + first(app, Testimonial).profile_photo_path)
    assert Image.open(io.BytesIO(photo.data)).size == (240, 240)


def test_form_still_works_without_pillow(app, client, make, monkeypatch):
    monkeypatch.setattr("app.public.PHOTOS_AVAILABLE", False)
    monkeypatch.setitem(app.jinja_env.globals, "photos_available", False)
    make.space(make.user(), field_configuration={"profile_photo": "required"})
    assert "Your photo" not in client.get("/s/acme").text
    assert client.post("/s/acme", data=ENTRY).status_code == 302


def test_owner_is_notified(app, client, make, monkeypatch):
    sent = []
    monkeypatch.setattr("app.public.send_email", lambda *args: sent.append(args))
    make.space(make.user())
    client.post("/s/acme", data=ENTRY)
    to, subject, body = sent[0]
    assert to == "owner@example.com" and "Acme" in subject and "/spaces/pub-acme/inbox" in body


# ---------- Publishing ----------

@pytest.mark.parametrize("blocked", [
    {"consent_given": False}, {"is_wall_of_love": False}, {"is_hidden": True}, {"deleted_at": now()}])
def test_embed_publishing_rules(client, make, blocked):
    space = make.space(make.user())
    make.testimonial(space, **{"is_wall_of_love": True, **blocked})
    assert "Great work" not in client.get("/embed/pub-acme").text


def test_embed_escapes_html_and_puts_favorites_first(client, make):
    space = make.space(make.user())
    make.testimonial(space, testimonial="<script>x</script>", is_wall_of_love=True)
    make.testimonial(space, testimonial="Older favorite", is_wall_of_love=True, is_favorite=True,
                     submitted_at=now() - timedelta(days=3))
    html = client.get("/embed/pub-acme").text
    assert "<script>x" not in html
    assert html.index("Older favorite") < html.index("&lt;script&gt;x")


def test_no_consent_cannot_go_on_wall(app, make, login):
    item = make.testimonial(make.space(make.user()), consent_given=False)
    login().post(f"/testimonials/{item}/wall")
    assert not first(app, Testimonial).is_wall_of_love


def test_edit_favorite_hide_delete(app, make, login):
    item = make.testimonial(make.space(make.user()))
    owner = login()
    owner.post(f"/testimonials/{item}/edit", data={"testimonial": "Fixed typo"})
    owner.post(f"/testimonials/{item}/favorite")
    owner.post(f"/testimonials/{item}/hide")
    owner.post(f"/testimonials/{item}/delete")
    row = first(app, Testimonial)
    assert row.testimonial == "Fixed typo" and row.is_favorite and row.is_hidden and row.deleted_at


def test_embed_settings_are_validated_and_saved(make, login, client):
    make.testimonial(make.space(make.user()), is_wall_of_love=True)
    owner = login()
    owner.post("/spaces/pub-acme/embed", data={
        "layout": "carousel", "background_color": "red;}</style>", "item_limit": "999"})
    html = client.get("/embed/pub-acme").text
    assert 'class="carousel ' in html and "red;}" not in html and "background: #ffffff" in html
    assert "out of 5" not in html
    preview = owner.get("/spaces/pub-acme/embed/preview?layout=masonry&show_rating=on").text
    assert 'class="masonry ' in preview and "5 out of 5" in preview


# ---------- Dashboard ----------

def test_dashboard_counts(make, login):
    space = make.space(make.user())
    make.testimonial(space)
    make.testimonial(space, email="ANN@secret.com", submitted_at=now() - timedelta(days=10))
    make.testimonial(space, email="b@x.com", deleted_at=now())
    owner = login()
    week, month = owner.get("/dashboard").text, owner.get("/dashboard?days=30").text
    assert "1 testimonial in the last 7 days" in week
    assert "2 testimonials in the last 30 days" in month
    assert "<dt>Testimonials</dt><dd>2</dd>" in week
    assert "<dt>Unique respondents</dt><dd>1</dd>" in week


# ---------- Spaces and plan limits ----------

def test_free_space_limit_and_pro_lifts_it(app, make, login):
    user = make.user()
    for i in range(3):
        make.space(user, slug=f"s{i}")
    owner = login()
    assert owner.post("/spaces/new", data=SPACE).location == "/billing"
    assert count(app, Space) == 3
    with app.app_context():
        db.session.get(User, user).subscription_status = "active"
        db.session.commit()
    owner.post("/spaces/new", data=SPACE)
    assert count(app, Space) == 4


def test_testimonial_limit_closes_the_form(app, client, make, monkeypatch):
    monkeypatch.setitem(__import__("app.models", fromlist=["PLANS"]).PLANS["free"], "testimonials", 1)
    make.testimonial(make.space(make.user()))
    assert "taking new testimonials" in client.get("/s/acme").text
    assert client.post("/s/acme", data=ENTRY).status_code == 403
    assert count(app, Testimonial) == 1


def test_slug_taken_and_space_delete(app, make, login):
    space = make.space(make.user())
    make.testimonial(space)
    owner = login()
    response = owner.post("/spaces/new", data={**SPACE, "slug": "acme"})
    assert response.status_code == 422 and "address is taken" in response.text
    owner.post("/spaces/pub-acme/delete")
    assert count(app, Space) == count(app, Testimonial) == 0
