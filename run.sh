rm -f db.sqlite3
SECRET_KEY=123
TOKEN=$(python -c "import secrets;print(secrets.token_urlsafe(32))")
echo "Writer: http://127.0.0.1:8000/s/$TOKEN"
DEBUG=1 WRITER_TOKEN=$TOKEN uv run python manage.py migrate
DEBUG=1 WRITER_TOKEN=$TOKEN uv run python manage.py runserver

