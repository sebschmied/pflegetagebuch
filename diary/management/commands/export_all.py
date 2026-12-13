from django.core.management.base import BaseCommand

from diary.exports import export_all_json


class Command(BaseCommand):
    help = "Dump all days and the audit log as JSON (manual backup)."

    def add_arguments(self, parser):
        parser.add_argument("-o", "--output", help="Output file (default: stdout)")

    def handle(self, *args, **options):
        out = export_all_json()
        if options["output"]:
            with open(options["output"], "w", encoding="utf-8") as fh:
                fh.write(out)
        else:
            self.stdout.write(out)
