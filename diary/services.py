from django.db import transaction
from django.utils import timezone

from .form_definition import FIELDS, SCHEMA_VERSION, value_of
from .models import AuditEvent, DayEntry, compute_hash

MAX_TEXT = 5000
MAX_ROWS = 200


class ChangeError(Exception):
    pass


def _is_empty(value):
    return value in (None, "", [], 0)


def _normalize(field, value):
    w = field.widget
    if w == "counter":
        try:
            return max(0, min(int(value or 0), 999))
        except (TypeError, ValueError):
            raise ChangeError(f"bad counter value for {field.id}")
    if w in ("scale5", "choice"):
        if value in ("", None):
            return ""
        if value not in {v for v, _ in field.options}:
            raise ChangeError(f"bad option for {field.id}")
        return value
    if w == "multi":
        if not isinstance(value, list):
            raise ChangeError(f"bad multi value for {field.id}")
        allowed = [v for v, _ in field.options]
        return [v for v in allowed if v in value]
    if w in ("text", "textarea", "time", "number"):
        if value is None:
            return ""
        if not isinstance(value, str):
            raise ChangeError(f"bad text value for {field.id}")
        return value[:MAX_TEXT]
    if w == "rows":
        if not isinstance(value, list) or len(value) > MAX_ROWS:
            raise ChangeError(f"bad rows value for {field.id}")
        rows = []
        for row in value:
            if not isinstance(row, dict) or not isinstance(row.get("uid"), str) or not row["uid"]:
                raise ChangeError(f"bad row in {field.id}")
            clean = {"uid": row["uid"][:40]}
            for col in field.columns:
                clean[col.id] = _normalize(col, row.get(col.id, [] if col.widget == "multi" else ""))
            rows.append(clean)
        return rows
    raise ChangeError(f"unknown widget {w}")


def _log(prev_hash, entry_date, field_id, old, new, kind, actor):
    ts = timezone.now()
    h = compute_hash(prev_hash, ts, entry_date, field_id, old, new, kind, actor)
    AuditEvent.objects.create(
        ts=ts, entry_date=entry_date, field_id=field_id, old_value=old, new_value=new,
        kind=kind, actor=actor, prev_hash=prev_hash, hash=h,
    )
    return h


def _row_events(field_id, old_rows, new_rows):
    old = {r["uid"]: r for r in old_rows}
    new = {r["uid"]: r for r in new_rows}
    for uid, row in new.items():
        if uid not in old:
            yield f"{field_id}[{uid}]", None, row, "row_add"
        elif old[uid] != row:
            yield f"{field_id}[{uid}]", old[uid], row, "row_edit"
    for uid, row in old.items():
        if uid not in new:
            yield f"{field_id}[{uid}]", row, None, "row_delete"


def compute_status(entry):
    if entry.status == "done":
        return "done"
    return "started" if any(not _is_empty(v) for v in entry.data.values()) else "empty"


@transaction.atomic
def apply_changes(entry, changes, actor="writer"):
    """Apply [{"field": id, "value": v}, ...] idempotently; every effective change is audited."""
    if not isinstance(changes, list):
        raise ChangeError("changes must be a list")
    entry = DayEntry.objects.select_for_update().get(pk=entry.pk)
    data = dict(entry.data)
    events = []
    for ch in changes:
        if not isinstance(ch, dict) or ch.get("field") not in FIELDS:
            raise ChangeError("unknown field")
        field = FIELDS[ch["field"]]
        new = _normalize(field, ch.get("value"))
        old = data.get(field.id)
        if field.widget == "rows":
            for ev in _row_events(field.id, old or [], new):
                events.append(ev)
        elif (old if old is not None else _empty_like(new)) != new:
            kind = "set"
            if field.widget == "counter":
                kind = "increment" if new > (old or 0) else "decrement"
            events.append((field.id, old, new, kind))
        else:
            continue
        if _is_empty(new):
            data.pop(field.id, None)
        else:
            data[field.id] = new
    for fld in FIELDS.values():
        if not fld.clear_when:
            continue
        ctrl, val = fld.clear_when
        cur = data.get(fld.id)
        if value_of(FIELDS[ctrl], data) == val and not _is_empty(cur):
            empty = 0 if fld.widget == "counter" else ""
            events.append((fld.id, cur, empty, "set"))
            data.pop(fld.id, None)
    if not events:
        return entry

    last = AuditEvent.objects.order_by("-id").first()
    prev = last.hash if last else ""
    for field_id, old, new, kind in events:
        prev = _log(prev, entry.date, field_id, old, new, kind, actor)

    entry.data = data
    entry.schema_version = SCHEMA_VERSION
    entry.status = compute_status(entry)
    today = timezone.localdate()
    if today > entry.date and str(today) not in entry.nachtraege:
        entry.nachtraege = [*entry.nachtraege, str(today)]
    entry.save()
    return entry


@transaction.atomic
def mark_done(entry, actor="writer"):
    """Set the day to done ("Fertig für heute"); idempotent, audited."""
    entry = DayEntry.objects.select_for_update().get(pk=entry.pk)
    if entry.status == "done":
        return entry
    last = AuditEvent.objects.order_by("-id").first()
    _log(last.hash if last else "", entry.date, "status", entry.status, "done", "status", actor)
    entry.status = "done"
    entry.done_at = timezone.now()
    today = timezone.localdate()
    if today > entry.date and str(today) not in entry.nachtraege:
        entry.nachtraege = [*entry.nachtraege, str(today)]
    entry.save()
    return entry


def _empty_like(new):
    return [] if isinstance(new, list) else 0 if isinstance(new, int) else ""


def verify_chain():
    """Return (ok, checked_count, first_bad_id)."""
    prev = ""
    count = 0
    for ev in AuditEvent.objects.order_by("id").iterator():
        if ev.prev_hash != prev or ev.hash != ev.expected_hash():
            return False, count, ev.id
        prev = ev.hash
        count += 1
    return True, count, None
