"""Build the local SQLite corpus without starting Django."""

import argparse
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from backend.core.database import ingest_pdf


def main():
    parser = argparse.ArgumentParser(description="Import an IPC PDF into Chatvocate's SQLite search index.")
    parser.add_argument("pdf", nargs="?", default=ROOT / "data" / "ipc.pdf")
    arguments = parser.parse_args()
    pdf_path = Path(arguments.pdf)
    if not pdf_path.is_file():
        parser.error(f"PDF not found: {pdf_path}")
    count = ingest_pdf(pdf_path)
    print(f"Imported {count} IPC sections from {pdf_path.name}.")


if __name__ == "__main__":
    main()
