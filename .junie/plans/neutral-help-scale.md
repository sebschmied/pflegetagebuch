---
sessionId: session-261213-110035-15uo
---

# Requirements

### Goal
Deploy the app on Railway (Postgres, production settings), with a secret writer token (Papa, write-only URL) and a reader login (Django user, read/export).

### Token model
- **Write token** = `WRITER_TOKEN` env var; Papa uses `https://<domain>/s/<token>/`. Can be plain or SHA-256 hex digest.
- **Read access** = Django user login at `/login/` -> `/leser/` (created with `createsuperuser`; no read token exists).

### Out of scope
Custom domain, backups automation beyond `export_all`, code changes beyond the small fixes below.

# Technical Design

### Findings
- `Procfile`: `release:` migrate + collectstatic, `web:` gunicorn. Railway ignores `release:`, so migrations need a different hook.
- `config/settings.py`: `SECRET_KEY` required when `DEBUG!=1`; `DATABASE_URL` via dj-database-url; `ALLOWED_HOSTS`, `CSRF_TRUSTED_ORIGINS`, SSL redirect + secure cookies when not DEBUG; whitenoise for static.
- `.python-version` 3.13, dependencies in `pyproject.toml` / `uv.lock` (Railway Railpack detects uv).
- `git ls-files` shows many app files (e.g. `diary/form_definition.py`, `services.py`, `exports.py`, static, `help.html`) as untracked/modified: **commit everything before pushing**.

### Proposed small changes
- Add `railway.json` (or `railway.toml`) with `startCommand`: `python manage.py migrate --noinput && python manage.py collectstatic --noinput && gunicorn config.wsgi --bind 0.0.0.0:$PORT`, plus healthcheck-free defaults.
- Add `RAILWAY_PUBLIC_DOMAIN` fallback in settings: append it to `ALLOWED_HOSTS` and `https://$RAILWAY_PUBLIC_DOMAIN` to `CSRF_TRUSTED_ORIGINS` (optional convenience).
- Update `README.md` Deploy section and `.env.example` accordingly.

### Manual walkthrough (given to user)
1. Commit and push repo to GitHub (check `.gitignore` excludes `db.sqlite3`, `.env`).
2. Railway: New Project -> Deploy from GitHub repo.
3. Add PostgreSQL service; in the app service Variables add `DATABASE_URL` = `${{Postgres.DATABASE_URL}}`.
4. Generate secrets locally: `python -c "import secrets;print(secrets.token_urlsafe(50))"` for `SECRET_KEY`, `...token_urlsafe(32)` for `WRITER_TOKEN`.
5. Set variables: `SECRET_KEY`, `DEBUG=0`, `WRITER_TOKEN`, `ALLOWED_HOSTS`, `CSRF_TRUSTED_ORIGINS` (https://...), `PATIENT_NAME`, `PATIENT_DOB`, `INSURANCE_NUMBER`, `INSURER`, `CAREGIVER_NAME`.
6. Settings -> Networking -> Generate Domain; put it into the two host variables; redeploy.
7. Create reader user: `railway link` then `railway ssh` (or `railway run` with the public DB URL) -> `python manage.py createsuperuser`; log in at `/login/`.
8. Open `/s/<WRITER_TOKEN>/`, save an entry, check it in `/leser/`, export, run `verify_audit`.
9. Give Papa the writer URL only (bookmark on phone); reader credentials to the reader only.
10. Rotation: new token -> update `WRITER_TOKEN` -> redeploy -> send new URL. Backups: `export_all -o backup.json` regularly plus Railway Postgres backups.

### Risks
- Wrong `CSRF_TRUSTED_ORIGINS` gives 403 on saves/login.
- `SECURE_SSL_REDIRECT` loops only if the proxy header is missing; Railway sets it.
- Token in URL appears in access logs/browser history; keep the URL private.

# Delivery Steps

### ✓ Step 1: Make the repo Railway-ready — complete
The latest GitHub changes include Railway startup configuration and public-domain handling; this stage is complete.

- `railway.json` runs migrate, collectstatic, and gunicorn on startup.
- `config/settings.py` adds `RAILWAY_PUBLIC_DOMAIN` to allowed hosts and trusted CSRF origins.
- README deployment instructions are updated.

### ! Step 2: Finish Railway production setup
The Railway deployment is checked, and the reader can log in and verify saved entries.

- Provide the walkthrough above (project, Postgres, variables, domain, createsuperuser, smoke test).
- Explain write token vs reader login and token rotation/backups.