# PRD: Testimonial Collection SaaS (Flask edition)

Converted from the original Laravel PRD. The product is the same; the stack is simpler
and the first version is a prototype.

## 1. Product

Businesses create public pages called **Spaces**, collect testimonials without making
respondents sign up, choose which to publish, and embed them on their own site.
Free accounts can upgrade to Pro through Stripe.

## 2. Stack

| Need | Original | This version |
| :--- | :--- | :--- |
| Backend | Laravel | Flask |
| Frontend | Inertia, React, shadcn/ui, Tailwind | Jinja templates, plain CSS, small scripts |
| Database | MySQL | PostgreSQL with SQLAlchemy and pg8000 |
| Auth | Laravel auth | Flask-Login |
| Billing | Cashier | Stripe Python SDK |
| Charts | Recharts | HTML and CSS bars |
| Queues | Laravel queues | Background thread for email; webhooks handled in the request |
| Tests | Pest | pytest on PostgreSQL |

## 3. Roles

- **Owner:** has an account; manages their own Spaces, testimonials, embeds and billing.
- **Respondent:** opens a public link and submits a testimonial, no account needed.

## 4. Features

### Accounts
Register with name, email and password; log in; log out. The dashboard requires login.

### Spaces
- Internal name, public title, subtitle, question to answer, unique address, rating on or off.
- Name and email are always required. Company, social link and photo can each be off,
  optional or required.
- One theme: Soft Color.
- After creation, show the public link with copy, visit and dashboard buttons.

### Public form
- Testimonial text is required. Rating (1–5) is required when enabled.
- Consent is optional to submit but required to publish.
- Honeypot field, plus a limit of 5 submissions a minute and 30 an hour per IP address.
- Photos must be JPG, PNG or WebP, up to 5 MB, and are re-encoded on upload.
- HTML is stored as plain text and escaped whenever it is shown.

### Inbox
Edit, favorite, hide, add to the Wall of Love, delete. A testimonial shows in embeds only if
consent was given, it's on the wall, it isn't hidden and it isn't deleted. Favorites come first.

### Embed
Masonry or carousel, dark cards, animation, background color, item count, and show or hide
rating, photo and company. Live preview without saving. Two-line snippet that renders an
auto-sized iframe. Email addresses never reach the embed.

### Dashboard
Totals for spaces, testimonials and unique respondents; plan and usage; submissions per day
(UTC) for 7 or 30 days; dismissible upgrade banner on Free.

### Plans

| | Free | Pro ($9.99 a month) |
| :--- | :--- | :--- |
| Spaces | 3 | 25 |
| Testimonials per Space | 100 | 1,000 |

Limits are enforced on the server. After a downgrade nothing is deleted, but Spaces over the
limit stop accepting submissions.

### Billing
Stripe Checkout to upgrade, Customer Portal to manage. Webhooks are signature-checked,
idempotent, logged and safe to retry. Plan status always comes from Stripe, never from the
redirect. A failed payment keeps Pro while Stripe retries the card.

### Notifications
Email the owner about each new testimonial, with a short preview and an inbox link.

## 5. Data model

`users`, `spaces`, `testimonials`, `embed_configs` and `stripe_events`. See `app/models.py`.

## 6. Deferred from the original PRD

- Password reset
- Email verification
- Durable job queue
- Database migrations

## 7. Out of scope

Video or audio, custom fields, teams, custom domains, public API, integrations, importing,
social publishing, AI editing, more paid plans, annual billing, localization.
