# Pflegetagebuch

Digital care diary (Django). See `.junie/handover.md` for the spec. Milestone 1: skeleton, writer token route, reader login.

## Local run

```
uv sync
DEBUG=1 WRITER_TOKEN=$(python -c "import secrets;print(secrets.token_urlsafe(32))") uv run python manage.py migrate
DEBUG=1 WRITER_TOKEN=<token> uv run python manage.py runserver
```

Writer URL: `/s/<WRITER_TOKEN>/`. Reader login: `/login/` (create user: `uv run python manage.py createsuperuser`).

## Deploy (Railway)

Connect the GitHub repo, add a Postgres service, set `DATABASE_URL=${{Postgres.DATABASE_URL}}` and the other env vars from `.env.example`. `railway.json` runs migrate + collectstatic + gunicorn on start. `RAILWAY_PUBLIC_DOMAIN` is added automatically to `ALLOWED_HOSTS` and `CSRF_TRUSTED_ORIGINS`. Create the reader with `railway ssh` -> `python manage.py createsuperuser`.

## Token rotation

Generate a new token (`python -c "import secrets;print(secrets.token_urlsafe(32))"`), set `WRITER_TOKEN` in Railway, redeploy, send the new URL to Papa. `WRITER_TOKEN` may also be the SHA-256 hex digest of the token.

## Audit log

Every change is stored in an append-only, hash-chained log. Check it with `uv run python manage.py verify_audit`.

## Tests

`uv run pytest`

## Reader area and exports

- Log in at `/login/`, then `/leser/`: pick a date range, browse days, view the change log (`/leser/protokoll/`).
- Export (PDF with change-log annex, Excel, CSV as ZIP) from `/leser/` for the chosen range.
- `uv run python manage.py verify_audit` re-checks the audit hash chain.
- `uv run python manage.py export_all -o backup.json` dumps all days and the audit log.
