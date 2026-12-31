# Project Testimonial

Testimonial-collection SaaS prototype. Requirements and deferred work: `docs/PRD.md`.

## Commands

Always use `python -m ...`. The work laptop blocks `pip.exe`, `flask.exe` and `pytest.exe`,
and its PowerShell doesn't support `&&`.

- Run: `python -m flask run --debug`
- Test: `python -m pytest` (one test: `python -m pytest -k rate_limit`). Needs PostgreSQL running.
- Create missing tables: `python -m flask init-db`. It does not alter existing ones; there are no
  migrations yet, so a changed column means recreating the dev database.

## Rules

- Don't add dependencies that need compiled files (DLL or .pyd); the work laptop blocks them.
  SQLAlchemy stays on 2.0, which falls back to plain Python; 2.1 does not. Pillow is optional: check `PHOTOS_AVAILABLE` before using it.
- PostgreSQL only. Don't add SQLite fallbacks; the models use JSONB and row locks.
- Server-rendered Jinja, plain CSS, small inline scripts. No frontend framework or build step.
- Owner routes fetch rows through the current user (`get_space`), so other people's rows return 404.
- `public_testimonials()` in `app/public.py` is the only query that feeds an embed. All
  publishing rules live there, and it must never select `email`.
- Plan limits come from `PLANS` in `app/models.py` and are checked while holding a row lock.
- Billing: never trust a redirect or an event's contents. Call `sync_user()`, which asks Stripe.
- Every POST form includes `m.csrf()`. Only the Stripe webhook is exempt.
- Never mark testimonial text `|safe`.
- In the UI, the orange speech bubble means "showing in embeds", and orange is used for nothing else.

## Done means

New behaviour has a test, `python -m pytest` passes, and `docs/PRD.md` is updated if scope changed.
