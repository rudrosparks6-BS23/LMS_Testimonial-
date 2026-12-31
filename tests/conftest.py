import os

import pytest
from dotenv import load_dotenv

from app import create_app
from app.extensions import db, limiter
from app.models import EmbedConfig, Space, Testimonial, User

load_dotenv()


@pytest.fixture(scope="session")
def app(tmp_path_factory):
    url = os.environ.get("TEST_DATABASE_URL", "postgresql://localhost/goodword_test")
    assert url.split("?")[0].endswith("_test"), "Tests wipe the database, so its name must end in _test"
    return create_app({
        "TESTING": True, "SECRET_KEY": "test", "SQLALCHEMY_DATABASE_URI": url,
        "WTF_CSRF_ENABLED": False, "UPLOAD_DIR": str(tmp_path_factory.mktemp("uploads")),
        "DEMO_BILLING": False, "SMTP_HOST": None, "STRIPE_SECRET_KEY": "sk_test_x",
        "STRIPE_PRICE_ID": "price_x", "STRIPE_WEBHOOK_SECRET": "whsec_test",
    })


@pytest.fixture(autouse=True)
def database(app):
    limiter.enabled = False
    with app.app_context():
        db.drop_all()
        db.create_all()
    yield
    with app.app_context():
        db.session.remove()
        db.engine.dispose()


@pytest.fixture
def client(app):
    return app.test_client()


@pytest.fixture
def make(app):
    """Create rows quickly: make.user(), make.space(user_id), make.testimonial(space_id)."""
    class Make:
        def _save(self, row):
            with app.app_context():
                db.session.add(row)
                db.session.commit()
                return row.id

        def user(self, email="owner@example.com", **extra):
            user = User(name="Owner", email=email, **extra)
            user.set_password("password1")
            return self._save(user)

        def space(self, user_id, slug="acme", **extra):
            values = dict(name="Acme", title="Hi", ask="How was it?", public_id=f"pub-{slug}",
                          field_configuration={}, embed=EmbedConfig())
            return self._save(Space(user_id=user_id, slug=slug, **{**values, **extra}))

        def testimonial(self, space_id, **extra):
            values = dict(name="Ann", email="ann@secret.com", testimonial="Great work", rating=5,
                          consent_given=True)
            return self._save(Testimonial(space_id=space_id, **{**values, **extra}))
    return Make()


@pytest.fixture
def login(app):
    def _login(email="owner@example.com"):
        client = app.test_client()
        response = client.post("/login", data={"email": email, "password": "password1"})
        assert response.status_code == 302
        return client
    return _login
