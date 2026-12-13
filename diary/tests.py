import io
import zipfile
import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache

TOKEN = "t" * 43


@pytest.fixture(autouse=True)
def _setup(settings):
    settings.WRITER_TOKEN = TOKEN
    settings.SECURE_SSL_REDIRECT = False
    cache.clear()


@pytest.mark.django_db
def test_valid_token(client):
    r = client.get(f"/s/{TOKEN}/", follow=True)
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


import json
from datetime import timedelta

from django.utils import timezone

from diary.models import AppendOnlyError, AuditEvent, DayEntry
from diary.services import apply_changes, verify_chain


def _entry(day=None):
    return DayEntry.objects.create(date=day or timezone.localdate())


@pytest.mark.django_db
def test_audit_chain_and_tamper():
    e = _entry()
    apply_changes(e, [{"field": "tagesform", "value": "guter_tag"}])
    apply_changes(e, [{"field": "a_toilette_x", "value": 1}])
    apply_changes(e, [{"field": "a_toilette_x", "value": 2}])
    kinds = list(AuditEvent.objects.values_list("kind", flat=True))
    assert kinds == ["set", "increment", "increment"]
    assert verify_chain() == (True, 3, None)
    ev = AuditEvent.objects.first()
    with pytest.raises(AppendOnlyError):
        ev.delete()
    with pytest.raises(AppendOnlyError):
        AuditEvent.objects.all().update(actor="x")
    AuditEvent.objects.filter(pk=ev.pk)._raw_delete(AuditEvent.objects.db)
    assert verify_chain()[0] is False


@pytest.mark.django_db
def test_no_event_without_change_and_status():
    e = _entry()
    apply_changes(e, [{"field": "a_toilette_x", "value": 0}])
    assert AuditEvent.objects.count() == 0
    e = apply_changes(e, [{"field": "tagesform", "value": "guter_tag"}])
    assert e.status == "started"
    e = apply_changes(e, [{"field": "tagesform", "value": ""}])
    assert e.status == "empty"


@pytest.mark.django_db
def test_rows_and_nachtraege():
    e = _entry(timezone.localdate() - timedelta(days=2))
    row = {"uid": "abc", "zeit": "10:00", "text": "x"}
    e = apply_changes(e, [{"field": "e_besonderes", "value": [row]}])
    assert e.nachtraege == [str(timezone.localdate())]
    apply_changes(e, [{"field": "e_besonderes", "value": [{**row, "text": "y"}]}])
    apply_changes(e, [{"field": "e_besonderes", "value": []}])
    assert [x.kind for x in AuditEvent.objects.all()] == ["row_add", "row_edit", "row_delete"]
    assert AuditEvent.objects.last().old_value["text"] == "y"
    assert verify_chain()[0]


@pytest.mark.django_db
def test_no_nachtrag_same_day():
    e = apply_changes(_entry(), [{"field": "tagesform", "value": "guter_tag"}])
    assert e.nachtraege == []


@pytest.mark.django_db
def test_day_page_and_save(client):
    today = timezone.localdate().isoformat()
    r = client.get(f"/s/{TOKEN}/tag/{today}/")
    assert r.status_code == 200
    assert "Jürgen" in r.content.decode()
    r = client.post(
        f"/s/{TOKEN}/tag/{today}/speichern/",
        json.dumps({"changes": [{"field": "tagesform", "value": "guter_tag"}]}),
        content_type="application/json",
    )
    assert r.status_code == 200 and r.json()["ok"]
    assert 'value="guter_tag" data-key="tagesform" data-widget="choice" checked' in client.get(
        f"/s/{TOKEN}/tag/{today}/"
    ).content.decode()
    bad = client.post(
        f"/s/{TOKEN}/tag/{today}/speichern/",
        json.dumps({"changes": [{"field": "nope", "value": 1}]}),
        content_type="application/json",
    )
    assert bad.status_code == 400


def test_future_day_404(client):
    d = (timezone.localdate() + timedelta(days=1)).isoformat()
    assert client.get(f"/s/{TOKEN}/tag/{d}/").status_code == 404


@pytest.mark.django_db
def test_calendar_status_and_gap(client):
    today = timezone.localdate()
    _entry(today - timedelta(days=3))
    r = client.get(f"/s/{TOKEN}/?monat={today.strftime('%Y-%m')}")
    assert r.status_code == 200
    html = r.content.decode()
    assert "Heute" in html and "Besonderes jetzt notieren" in html
    weeks = r.context["weeks"]
    cells = [c for w in weeks for c in w if c]
    gaps = [c for c in cells if c["gap"]]
    assert all(c["date"] > today - timedelta(days=3) or c["date"] == today - timedelta(days=3) for c in gaps)
    assert all(c["date"] < today for c in gaps)


@pytest.mark.django_db
def test_done_button(client):
    today = timezone.localdate().isoformat()
    r = client.post(f"/s/{TOKEN}/tag/{today}/fertig/")
    assert r.status_code == 200
    e = DayEntry.objects.get(date=today)
    assert e.status == "done" and e.done_at
    client.post(f"/s/{TOKEN}/tag/{today}/fertig/")
    assert AuditEvent.objects.filter(kind="status").count() == 1
    assert verify_chain()[0]
    assert "Bestätigt am" in client.get(f"/s/{TOKEN}/tag/{today}/").content.decode()


def test_help_page(client):
    assert client.get(f"/s/{TOKEN}/hilfe/").status_code == 200


@pytest.fixture
def reader(client):
    get_user_model().objects.create_user("seb", password="pw-12345-xyz")
    client.login(username="seb", password="pw-12345-xyz")
    return client


@pytest.mark.django_db
def test_exports(reader, client):
    today = timezone.localdate().isoformat()
    client.post(f"/s/{TOKEN}/tag/{today}/speichern/", data=json.dumps({"changes": [
        {"field": "a_treppe", "value": "viel_hilfe"}, {"field": "a_toilette_x", "value": 2},
        {"field": "e_besonderes", "value": [{"uid": "u1", "zeit": "10:00", "text": "Sturz ä"}]}]}),
        content_type="application/json")
    client.post(f"/s/{TOKEN}/tag/{today}/fertig/")
    q = f"?von={today}&bis={today}"
    pdf = client.get("/leser/export/" + q + "&format=pdf")
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")
    xlsx = client.get("/leser/export/" + q + "&format=xlsx")
    assert xlsx.content.startswith(b"PK")
    z = zipfile.ZipFile(io.BytesIO(client.get("/leser/export/" + q + "&format=csv").content))
    assert set(z.namelist()) == {"tage.csv", "zeilen.csv", "protokoll.csv"}
    assert "viel Hilfe" in z.read("tage.csv").decode()
    assert client.get("/leser/" + q).status_code == 200
    assert client.get("/leser/protokoll/" + q).status_code == 200
    assert client.get(f"/leser/tag/{today}/").status_code == 200


@pytest.mark.django_db
def test_exports_require_login(client):
    assert client.get("/leser/export/?format=pdf").status_code == 302


@pytest.mark.django_db
def test_export_all_command():
    from django.core.management import call_command
    out = io.StringIO()
    call_command("export_all", stdout=out)
    assert json.loads(out.getvalue())["days"] == []


@pytest.mark.django_db
def test_no_clears_dependent_counter():
    from datetime import date
    from diary.models import DayEntry
    from diary.services import apply_changes
    e = DayEntry.objects.create(date=date(2024, 1, 1))
    e = apply_changes(e, [{"field": "nacht_gerufen", "value": "ja"}, {"field": "nacht_gerufen_x", "value": 2}])
    assert e.data["nacht_gerufen_x"] == 2
    e = apply_changes(e, [{"field": "nacht_gerufen", "value": "nein"}])
    assert "nacht_gerufen_x" not in e.data
    e = apply_changes(e, [{"field": "nacht_gerufen_x", "value": 3}])
    assert "nacht_gerufen_x" not in e.data
