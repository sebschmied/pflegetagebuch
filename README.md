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

Connect the GitHub repo, add a Postgres plugin, set the env vars from `.env.example`. `Procfile` runs migrations on release.

## Token rotation

Generate a new token (`python -c "import secrets;print(secrets.token_urlsafe(32))"`), set `WRITER_TOKEN` in Railway, redeploy, send the new URL to Papa. `WRITER_TOKEN` may also be the SHA-256 hex digest of the token.

## Tests

`uv run pytest`
