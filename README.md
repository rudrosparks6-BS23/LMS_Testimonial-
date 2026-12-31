# Project Testimonial

A small testimonial-collection SaaS. Create a page, share the link, pick the
testimonials you like, and paste two lines of HTML to show them on your site.

Flask, PostgreSQL, SQLAlchemy, Jinja, plain CSS and Stripe. There is no frontend build step.

## Run it

You need Python 3.10+ and either Docker or your own PostgreSQL. Start the database first,
from the folder that contains `requirements.txt`:

```bash
docker compose up -d
```

**Windows (PowerShell)**, one line at a time:

```powershell
python -m venv venv
venv\Scripts\activate
python -m pip install -r requirements.txt
copy .env.example .env
python -m flask init-db
python -m flask seed
python -m flask run --debug
```

**macOS or Linux:**

```bash
python3 -m venv venv
source venv/bin/activate
python -m pip install -r requirements.txt
cp .env.example .env
python -m flask init-db
python -m flask seed
python -m flask run --debug
```

`seed` is optional demo data. Every command goes through `python -m` because some work
laptops block the `pip.exe`, `flask.exe` and `pytest.exe` files that a virtual environment creates.

The database driver (pg8000) is pure Python for the same reason. Pillow is the one package that
needs compiled files. If it's blocked, the app still runs with profile photo uploads turned off.

Open http://localhost:5000 and log in with `demo@example.com` / `demo1234`.
The demo's public form is at http://localhost:5000/s/demo.

Port 5000 taken (common on macOS)? Use `python -m flask run --debug -p 5001`.

**Without Docker**, create the databases yourself and put your own details in `.env`:

```sql
CREATE ROLE goodword LOGIN PASSWORD 'goodword';
CREATE DATABASE goodword OWNER goodword;
CREATE DATABASE goodword_test OWNER goodword;
```

## Test it

```bash
python -m pytest
```

Tests use a real PostgreSQL database and wipe it, so its name must end in `_test`.

## Billing

With no Stripe key and `DEMO_BILLING=1`, the billing page has a "Simulate upgrade" button.

For real Stripe test mode:

1. Create a $9.99 monthly price in Stripe and set `STRIPE_PRICE_ID` and `STRIPE_SECRET_KEY`.
2. Run `stripe listen --forward-to localhost:5000/webhooks/stripe` and copy the secret it
   prints into `STRIPE_WEBHOOK_SECRET`.
3. Turn on the Customer Portal in Stripe's settings.

## Layout

| Path | What's there |
| :--- | :--- |
| `app/models.py` | Tables and plan limits |
| `app/auth.py` | Register, log in, log out |
| `app/spaces.py` | Dashboard, spaces, inbox, embed builder |
| `app/public.py` | Public form and embed |
| `app/billing.py` | Stripe Checkout, portal, webhooks |
| `app/static/embed.js` | Script that customers paste into their site |
| `docs/PRD.md` | The requirements, with what's deferred |
| `CLAUDE.md` | Working notes for Claude Code |

## Before real users

Add password reset and email verification, database migrations, a job queue for email,
a shared rate-limit store such as Redis, and a production server behind HTTPS
(`SECURE_COOKIES=1`). If it sits behind a proxy, add Werkzeug's `ProxyFix`, or every
visitor will share one rate limit.
