import hashlib
import hmac
import calendar
import json
from datetime import date, timedelta
from functools import wraps

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.core.cache import cache
from django.http import Http404, HttpResponse, HttpResponseBadRequest, JsonResponse
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from . import exports
from .form_definition import FIELDS, SECTIONS, value_of
from .models import DayEntry
from .services import ChangeError, apply_changes, mark_done, verify_chain

MAX_BAD_TOKENS = 10
BAD_TOKEN_WINDOW = 600  # seconds


def _client_ip(request):
    forwarded = request.META.get("HTTP_X_FORWARDED_FOR", "")
    return forwarded.split(",")[0].strip() or request.META.get("REMOTE_ADDR", "")


def token_is_valid(candidate: str) -> bool:
    configured = settings.WRITER_TOKEN
    if not configured:
        return False
    candidate_hash = hashlib.sha256(candidate.encode()).hexdigest()
    return hmac.compare_digest(candidate, configured) or hmac.compare_digest(
        candidate_hash, configured.lower()
    )


def writer_required(view):
    @wraps(view)
    def wrapped(request, token, *args, **kwargs):
        key = f"badtoken:{_client_ip(request)}"
        if cache.get(key, 0) >= MAX_BAD_TOKENS:
            raise Http404
        if not token_is_valid(token):
            try:
                cache.incr(key)
            except ValueError:
                cache.set(key, 1, BAD_TOKEN_WINDOW)
            raise Http404
        request.writer_token = token
        return view(request, *args, **kwargs)

    return wrapped


def _parse_day(day: str) -> date:
    try:
        d = date.fromisoformat(day)
    except ValueError:
        raise Http404
    if d > timezone.localdate():
        raise Http404
    return d


MONTHS = ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September",
          "Oktober", "November", "Dezember"]


def _month_param(value, today):
    try:
        y, m = value.split("-")
        first = date(int(y), int(m), 1)
    except (ValueError, AttributeError):
        return today.replace(day=1)
    return min(max(first, date(2000, 1, 1)), today.replace(day=1))


def calendar_weeks(month_first, today):
    entries = {e.date: e for e in DayEntry.objects.filter(
        date__year=month_first.year, date__month=month_first.month)}
    first_entry = DayEntry.objects.order_by("date").values_list("date", flat=True).first()
    weeks = []
    for week in calendar.Calendar(0).monthdatescalendar(month_first.year, month_first.month):
        row = []
        for d in week:
            if d.month != month_first.month:
                row.append(None)
                continue
            e = entries.get(d)
            status = e.status if e else "empty"
            future = d > today
            gap = (not future and d < today and status == "empty"
                   and first_entry is not None and d >= first_entry)
            row.append({"date": d, "status": status, "future": future, "gap": gap,
                        "today": d == today})
        weeks.append(row)
    return weeks


@writer_required
def writer_home(request):
    today = timezone.localdate()
    month = _month_param(request.GET.get("monat"), today)
    prev_month = (month - timedelta(days=1)).replace(day=1)
    next_month = (month + timedelta(days=31)).replace(day=1)
    return render(request, "diary/writer_home.html", {
        "today": today,
        "weeks": calendar_weeks(month, today),
        "month_label": f"{MONTHS[month.month - 1]} {month.year}",
        "prev_month": prev_month.strftime("%Y-%m"),
        "next_month": next_month.strftime("%Y-%m") if next_month <= today else None,
        "token": request.writer_token,
    })


@writer_required
def help_page(request):
    return render(request, "diary/help.html", {"token": request.writer_token})


@require_POST
@writer_required
def day_done(request, day):
    d = _parse_day(day)
    entry, _ = DayEntry.objects.get_or_create(date=d)
    entry = mark_done(entry)
    return JsonResponse({"ok": True, "done_at": timezone.localtime(entry.done_at).strftime("%H:%M")})


@writer_required
def day_page(request, day):
    d = _parse_day(day)
    entry = DayEntry.objects.filter(date=d).first()
    data = dict(entry.data) if entry else {}
    defaults = {
        f.id: getattr(settings, f.default_setting)
        for f in FIELDS.values()
        if f.default_setting and f.id not in data
    }
    defaults.update({f.id: f.default for f in FIELDS.values() if f.default and f.id not in data})
    return render(
        request,
        "diary/day.html",
        {
            "day": d,
            "sections": SECTIONS,
            "values": {**defaults, **data},
            "nachtraege": entry.nachtraege if entry else [],
            "save_url": request.path.rstrip("/") + "/speichern/",
            "patient": settings.PATIENT_NAME,
            "token": request.writer_token,
            "done_at": entry.done_at if entry else None,
            "done_url": request.path.rstrip("/") + "/fertig/",
            "new_row": request.GET.get("neu", ""),
        },
    )


@require_POST
@writer_required
def day_save(request, day):
    d = _parse_day(day)
    try:
        changes = json.loads(request.body)["changes"]
    except (ValueError, KeyError, TypeError):
        return HttpResponseBadRequest("bad payload")
    entry, _ = DayEntry.objects.get_or_create(date=d)
    try:
        entry = apply_changes(entry, changes, actor="writer")
    except ChangeError as exc:
        return HttpResponseBadRequest(str(exc))
    return JsonResponse(
        {
            "ok": True,
            "saved_at": timezone.localtime().strftime("%H:%M"),
            "nachtraege": entry.nachtraege,
        }
    )


def _reader_range(request):
    return exports.parse_range(request.GET.get("von"), request.GET.get("bis"))


@login_required
def reader_home(request):
    d1, d2 = _reader_range(request)
    entries = exports.entries_in(d1, d2)
    return render(request, "diary/reader_home.html", {
        "patient": settings.PATIENT_NAME, "d1": d1, "d2": d2, "entries": entries,
        "chain": verify_chain(),
    })


@login_required
def reader_day(request, day):
    try:
        d = date.fromisoformat(day)
    except ValueError:
        raise Http404
    entry = DayEntry.objects.filter(date=d).first()
    if not entry:
        raise Http404
    return render(request, "diary/reader_day.html", {
        "entry": entry, "summary": exports.day_summary(entry),
        "events": [(e, exports.field_label(e.field_id)) for e in exports.events_in(d, d)],
    })


@login_required
def reader_audit(request):
    d1, d2 = _reader_range(request)
    ok, count, bad = verify_chain()
    return render(request, "diary/reader_audit.html", {
        "d1": d1, "d2": d2, "chain_ok": ok, "chain_count": count,
        "events": [(e, exports.field_label(e.field_id)) for e in exports.events_in(d1, d2)],
    })


@login_required
def reader_export(request):
    d1, d2 = _reader_range(request)
    fmt = request.GET.get("format", "pdf")
    name = f"pflegetagebuch_{d1}_{d2}"
    if fmt == "csv":
        content, ctype, ext = exports.build_csv_zip(d1, d2), "application/zip", "zip"
    elif fmt == "xlsx":
        content, ext = exports.build_xlsx(d1, d2), "xlsx"
        ctype = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    else:
        content, ctype, ext = exports.build_pdf(d1, d2), "application/pdf", "pdf"
    resp = HttpResponse(content, content_type=ctype)
    resp["Content-Disposition"] = f'attachment; filename="{name}.{ext}"'
    return resp


def robots_txt(request):
    return HttpResponse("User-agent: *\nDisallow: /\n", content_type="text/plain")
