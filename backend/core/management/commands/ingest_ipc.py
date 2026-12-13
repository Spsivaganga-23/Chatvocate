from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from backend.core.database import ingest_pdf


class Command(BaseCommand):
    help = "Extract numbered sections from an IPC PDF into the local SQLite corpus."

    def add_arguments(self, parser):
        parser.add_argument(
            "--pdf",
            default=str(settings.BASE_DIR / "data" / "ipc.pdf"),
            help="Path to the source IPC PDF (defaults to data/ipc.pdf).",
        )

    def handle(self, *args, **options):
        pdf_path = Path(options["pdf"])
        if not pdf_path.is_file():
            raise CommandError(f"IPC PDF not found: {pdf_path}")
        try:
            count = ingest_pdf(pdf_path)
        except (OSError, RuntimeError) as error:
            raise CommandError(str(error)) from error
        self.stdout.write(self.style.SUCCESS(f"Imported {count} IPC sections into SQLite from {pdf_path.name}."))
