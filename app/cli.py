"""flask init-db  and  flask seed"""
from datetime import timedelta

import click
from sqlalchemy.exc import DBAPIError

from .extensions import db
from .models import EmbedConfig, Space, Testimonial, User, now

SAMPLES = [  # name, company, rating, days ago, text
    ("Maya Lindqvist", "Fernhill Studio", 5, 0, "We had our first ten customer quotes by the end of the week. Setup took less time than writing the email asking for them."),
    ("Tomás Rivera", "Northbeam Coffee", 5, 1, "Customers fill it in on their phones while they wait for a flat white. I read the new ones every morning."),
    ("Priya Nair", None, 4, 1, "Simple and friendly. I'd love a second theme one day."),
    ("Owen Achterberg", "Loop Cycles", 5, 2, "The carousel went onto our shop page in one paste. It looks like it was always there."),
    ("Hana Sato", "Paperplane", 5, 3, "Nobody asked me to make an account. I wrote two lines, pressed send and got on with my day."),
    ("Dele Okafor", "Brightline Tutors", 4, 5, "Parents actually reply now. The question at the top gives them somewhere to start."),
    ("Ines Moreau", None, 5, 9, "Lovely little tool. It does one job and does it properly."),
    ("Jakob Weiss", "Weiss Joinery", 5, 14, "I build kitchens, not websites, and I still managed this without calling anyone."),
    ("Ruth Adeyemi", "Harbour Yoga", 3, 20, "Works well. I'd like more control over the order."),
    ("Callum Reid", "Reid & Daughters", 5, 26, "Our quote page used to be blank. Now it's the part people mention on the phone."),
]


def check_database():
    """Fail with a readable message instead of a long traceback."""
    try:
        db.session.execute(db.text("SELECT 1"))
    except DBAPIError as error:
        raise click.ClickException(
            "Can't connect to PostgreSQL. Check that it's running and that DATABASE_URL "
            f"in .env is right.\n\n{error.orig}") from None


def register(app):
    @app.cli.command("init-db")
    def init_db():
        """Create any missing tables."""
        check_database()
        db.create_all()
        click.echo("Tables ready.")

    @app.cli.command("seed")
    def seed():
        """Add a demo account with made-up testimonials."""
        check_database()
        if db.session.scalar(db.select(User).where(User.email == "demo@example.com")):
            click.echo("Demo account already exists.")
            return
        user = User(name="Demo Owner", email="demo@example.com")
        user.set_password("demo1234")
        space = Space(
            owner=user, name="Website customers", slug="demo", title="How did we do?",
            subtitle="It takes about a minute, and we read every one.",
            ask="What were you trying to get done, and how did it go?",
            field_configuration={"company_name": "optional", "social_url": "off",
                                 "profile_photo": "optional"},
            embed=EmbedConfig(background_color="#e7f0eb"))
        for i, (name, company, rating, days, text) in enumerate(SAMPLES):
            space.testimonials.append(Testimonial(
                name=name, email=f"person{i}@example.com", company_name=company, rating=rating,
                testimonial=text, consent_given=i != 8, is_wall_of_love=i not in (2, 8),
                is_favorite=i in (0, 3), submitted_at=now() - timedelta(days=days)))
        db.session.add(space)
        db.session.commit()
        click.echo("Log in with demo@example.com / demo1234. Public form: /s/demo")
