from django.core.management.base import BaseCommand, CommandError

from diary.services import verify_chain


class Command(BaseCommand):
    help = "Re-check the audit log hash chain."

    def handle(self, *args, **options):
        ok, count, bad = verify_chain()
        if not ok:
            raise CommandError(f"Hash chain BROKEN at event id {bad} (after {count} valid events)")
        self.stdout.write(self.style.SUCCESS(f"Hash chain OK ({count} events)"))
