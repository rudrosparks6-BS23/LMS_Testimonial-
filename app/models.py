import uuid
from datetime import datetime, timezone

from flask_login import UserMixin
from sqlalchemy.dialects.postgresql import JSONB
from werkzeug.security import check_password_hash, generate_password_hash

from .extensions import db, login_manager

PLANS = {
    "free": {"name": "Free", "price": "$0", "spaces": 3, "testimonials": 100},
    "pro": {"name": "Pro", "price": "$9.99", "spaces": 25, "testimonials": 1000},
}
# past_due keeps Pro while Stripe retries the card; Stripe then cancels the subscription.
PRO_STATUSES = {"active", "trialing", "past_due"}


def now():
    return datetime.now(timezone.utc)


def new_public_id():
    return uuid.uuid4().hex


class Timestamps:
    created_at = db.Column(db.DateTime(timezone=True), default=now, nullable=False)
    updated_at = db.Column(db.DateTime(timezone=True), default=now, onupdate=now, nullable=False)


class User(UserMixin, Timestamps, db.Model):
    __tablename__ = "users"
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    email = db.Column(db.String(255), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    stripe_customer_id = db.Column(db.String(255), unique=True)
    subscription_status = db.Column(db.String(40))  # mirrors Stripe; None = never subscribed
    spaces = db.relationship("Space", back_populates="owner", order_by="Space.created_at.desc()")

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)

    @property
    def plan_key(self):
        return "pro" if self.subscription_status in PRO_STATUSES else "free"

    @property
    def plan(self):
        return PLANS[self.plan_key]


@login_manager.user_loader
def load_user(user_id):
    return db.session.get(User, int(user_id))


class Space(Timestamps, db.Model):
    __tablename__ = "spaces"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.ForeignKey("users.id"), nullable=False, index=True)
    public_id = db.Column(db.String(32), unique=True, nullable=False, default=new_public_id)
    name = db.Column(db.String(120), nullable=False)
    slug = db.Column(db.String(80), unique=True, nullable=False)
    title = db.Column(db.String(160), nullable=False)
    subtitle = db.Column(db.String(300), nullable=False, default="")
    ask = db.Column(db.Text, nullable=False)
    theme = db.Column(db.String(30), nullable=False, default="soft")
    rating_enabled = db.Column(db.Boolean, nullable=False, default=True)
    field_configuration = db.Column(JSONB, nullable=False, default=dict)  # field -> off/optional/required

    owner = db.relationship("User", back_populates="spaces")
    testimonials = db.relationship("Testimonial", back_populates="space", cascade="all, delete-orphan")
    embed = db.relationship("EmbedConfig", back_populates="space", uselist=False,
                            cascade="all, delete-orphan")

    @property
    def testimonial_count(self):
        return db.session.scalar(
            db.select(db.func.count(Testimonial.id)).where(
                Testimonial.space_id == self.id, Testimonial.deleted_at.is_(None)))

    @property
    def is_full(self):
        return self.testimonial_count >= self.owner.plan["testimonials"]


class Testimonial(Timestamps, db.Model):
    __tablename__ = "testimonials"
    __table_args__ = (
        db.CheckConstraint("rating IS NULL OR rating BETWEEN 1 AND 5", name="rating_range"),
        db.Index("ix_testimonials_space_submitted", "space_id", "submitted_at"),
    )
    id = db.Column(db.Integer, primary_key=True)
    space_id = db.Column(db.ForeignKey("spaces.id"), nullable=False)
    name = db.Column(db.String(120), nullable=False)
    email = db.Column(db.String(255), nullable=False)
    company_name = db.Column(db.String(120))
    social_url = db.Column(db.String(500))
    profile_photo_path = db.Column(db.String(80))
    testimonial = db.Column(db.Text, nullable=False)
    rating = db.Column(db.SmallInteger)
    consent_given = db.Column(db.Boolean, nullable=False, default=False)
    is_favorite = db.Column(db.Boolean, nullable=False, default=False)
    is_wall_of_love = db.Column(db.Boolean, nullable=False, default=False)
    is_hidden = db.Column(db.Boolean, nullable=False, default=False)
    submitted_at = db.Column(db.DateTime(timezone=True), nullable=False, default=now)
    deleted_at = db.Column(db.DateTime(timezone=True))

    space = db.relationship("Space", back_populates="testimonials")

    @property
    def is_public(self):
        return (self.consent_given and self.is_wall_of_love
                and not self.is_hidden and self.deleted_at is None)


class EmbedConfig(Timestamps, db.Model):
    __tablename__ = "embed_configs"
    id = db.Column(db.Integer, primary_key=True)
    space_id = db.Column(db.ForeignKey("spaces.id"), unique=True, nullable=False)
    layout = db.Column(db.String(20), nullable=False, default="masonry")
    dark_mode = db.Column(db.Boolean, nullable=False, default=False)
    animation_enabled = db.Column(db.Boolean, nullable=False, default=True)
    background_color = db.Column(db.String(7), nullable=False, default="#ffffff")
    item_limit = db.Column(db.Integer, nullable=False, default=12)
    display_options = db.Column(JSONB, nullable=False, default=lambda: {
        "rating": True, "photo": True, "company": True})

    space = db.relationship("Space", back_populates="embed")


class StripeEvent(db.Model):
    """Processed webhook ids, so a repeated delivery is ignored."""
    __tablename__ = "stripe_events"
    id = db.Column(db.String(255), primary_key=True)
    type = db.Column(db.String(80), nullable=False)
    processed_at = db.Column(db.DateTime(timezone=True), nullable=False, default=now)
