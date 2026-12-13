import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache

TOKEN = "t" * 43


@pytest.fixture(autouse=True)
def _setup(settings):
    settings.WRITER_TOKEN = TOKEN
    settings.SECURE_SSL_REDIRECT = False
    cache.clear()


def test_valid_token(client):
    r = client.get(f"/s/{TOKEN}/")
    assert r.status_code == 200
    assert r["Referrer-Policy"] == "no-referrer"
    assert "noindex" in r["X-Robots-Tag"]


def test_wrong_token_404(client):
    assert client.get("/s/wrong/").status_code == 404


def test_rate_limit(client):
    for _ in range(12):
        client.get("/s/wrong/")
    assert client.get(f"/s/{TOKEN}/").status_code == 404


def test_robots(client):
    assert "Disallow: /" in client.get("/robots.txt").content.decode()


@pytest.mark.django_db
def test_reader_login(client):
    assert client.get("/leser/").status_code == 302
    get_user_model().objects.create_user("seb", password="pw-12345-xyz")
    client.login(username="seb", password="pw-12345-xyz")
    assert client.get("/leser/").status_code == 200
