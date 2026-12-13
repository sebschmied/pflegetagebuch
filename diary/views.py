import hashlib
import hmac

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.core.cache import cache
from django.http import Http404, HttpResponse
from django.shortcuts import render
from django.utils import timezone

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


def writer_home(request, token):
    key = f"badtoken:{_client_ip(request)}"
    if cache.get(key, 0) >= MAX_BAD_TOKENS:
        raise Http404
    if not token_is_valid(token):
        try:
            cache.incr(key)
        except ValueError:
            cache.set(key, 1, BAD_TOKEN_WINDOW)
        raise Http404
    return render(
        request,
        "diary/writer_home.html",
        {"today": timezone.localdate(), "patient": settings.PATIENT_NAME},
    )


@login_required
def reader_home(request):
    return render(request, "diary/reader_home.html", {"patient": settings.PATIENT_NAME})


def robots_txt(request):
    return HttpResponse("User-agent: *\nDisallow: /\n", content_type="text/plain")
