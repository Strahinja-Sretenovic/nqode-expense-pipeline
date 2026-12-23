"""Run all claims through extraction and policy, and write results.csv."""

import csv
import logging
from pathlib import Path

from pypdf.errors import PyPdfError

from expense_pipeline.extraction import ExtractionError, FactExtractor
from expense_pipeline.gemini import GeminiError
from expense_pipeline.models import Claim, DocumentFacts, Policy
from expense_pipeline.policy import Result, find_duplicates, not_readable, review

COLUMNS = ["id", "category", "amount_eur", "decision", "reasoning"]

logger = logging.getLogger(__name__)


class PipelineError(Exception):
    """The run as a whole failed, so there are no results worth saving."""


def run(claims: list[Claim], documents: Path, policy: Policy, extractor: FactExtractor) -> list[Result]:
    facts_by_claim: dict[int, DocumentFacts] = {}
    errors: dict[int, Exception] = {}
    for number, claim in enumerate(claims, start=1):
        logger.info("[%d/%d] claim %d: %s", number, len(claims), claim.id, claim.document)
        try:
            facts_by_claim[claim.id] = extractor.extract(claim, documents / claim.document)
        except (ExtractionError, GeminiError, PyPdfError, OSError) as error:
            logger.warning("claim %d goes to manual review: %s", claim.id, error)
            errors[claim.id] = error
    if errors and not facts_by_claim:
        raise PipelineError(f"no document could be processed; last error: {error_text(errors)}")

    # Duplicates can only be seen once every document has been read.
    duplicates = find_duplicates(facts_by_claim)
    return [
        not_readable(claim, errors[claim.id]) if claim.id in errors
        else review(claim, facts_by_claim[claim.id], duplicates.get(claim.id, []), policy)
        for claim in claims
    ]


def error_text(errors: dict[int, Exception]) -> str:
    return str(list(errors.values())[-1])


def save_results(results: list[Result], path: Path) -> None:
    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.writer(file, lineterminator="\n")
        writer.writerow(COLUMNS)
        for result in results:
            writer.writerow([result.id, result.category, f"{result.amount_eur:.2f}", result.decision, result.reasoning])
