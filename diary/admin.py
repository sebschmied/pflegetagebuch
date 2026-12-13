from django.contrib import admin

from .models import AuditEvent, DayEntry


class ReadOnlyAdmin(admin.ModelAdmin):
    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(DayEntry)
class DayEntryAdmin(ReadOnlyAdmin):
    list_display = ("date", "status", "updated_at")


@admin.register(AuditEvent)
class AuditEventAdmin(ReadOnlyAdmin):
    list_display = ("id", "ts", "entry_date", "field_id", "kind", "actor")
