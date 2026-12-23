"""Read the pipeline inputs: claims, PDF documents and the expense policy."""

import csv
from pathlib import Path

from pypdf import PdfReader

from expense_pipeline.models import Claim, Policy


def load_claims(path: Path) -> list[Claim]:
    with path.open(encoding="utf-8-sig", newline="") as file:
        return [Claim(**row) for row in csv.DictReader(file)]


def load_policy(path: Path) -> Policy:
    return Policy.model_validate_json(path.read_text(encoding="utf-8"))


def read_document_text(path: Path) -> str:
    """Return the PDF text with its table layout. Empty when the PDF has no text layer (a scan)."""
    pages = [page.extract_text(extraction_mode="layout") for page in PdfReader(path).pages]
    lines = "\n".join(pages).splitlines()
    return "\n".join(line.rstrip() for line in lines if line.strip())
