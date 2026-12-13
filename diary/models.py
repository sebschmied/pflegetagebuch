import hashlib
import json
from datetime import timezone as dt_timezone

from django.db import models

from .form_definition import SCHEMA_VERSION


class DayEntry(models.Model):
    STATUS = [("empty", "leer"), ("started", "begonnen"), ("done", "fertig")]

    date = models.DateField(unique=True)
    data = models.JSONField(default=dict, blank=True)
    status = models.CharField(max_length=10, choices=STATUS, default="empty")
    done_at = models.DateTimeField(null=True, blank=True)
    nachtraege = models.JSONField(default=list, blank=True)
    schema_version = models.PositiveIntegerField(default=SCHEMA_VERSION)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return str(self.date)


class AppendOnlyError(Exception):
    pass


class AuditQuerySet(models.QuerySet):
    def update(self, **kwargs):
        raise AppendOnlyError("audit log is append-only")

    def delete(self):
        raise AppendOnlyError("audit log is append-only")


def compute_hash(prev_hash, ts, entry_date, field_id, old, new, kind, actor):
    payload = json.dumps(
        {
            "ts": ts.astimezone(dt_timezone.utc).isoformat(),
            "entry_date": str(entry_date),
            "field_id": field_id,
            "old": old,
            "new": new,
            "kind": kind,
            "actor": actor,
        },
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":"),
    )
    return hashlib.sha256((prev_hash + payload).encode()).hexdigest()


class AuditEvent(models.Model):
    KINDS = ["set", "increment", "decrement", "row_add", "row_edit", "row_delete", "status"]

    ts = models.DateTimeField()
    entry_date = models.DateField(db_index=True)
    field_id = models.CharField(max_length=120)
    old_value = models.JSONField(null=True, blank=True)
    new_value = models.JSONField(null=True, blank=True)
    kind = models.CharField(max_length=12)
    actor = models.CharField(max_length=10, default="writer")
    prev_hash = models.CharField(max_length=64, blank=True)
    hash = models.CharField(max_length=64)

    objects = AuditQuerySet.as_manager()

    class Meta:
        ordering = ["id"]

    def save(self, *args, **kwargs):
        if self.pk is not None:
            raise AppendOnlyError("audit log is append-only")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise AppendOnlyError("audit log is append-only")

    def expected_hash(self):
        return compute_hash(
            self.prev_hash, self.ts, self.entry_date, self.field_id,
            self.old_value, self.new_value, self.kind, self.actor,
        )
