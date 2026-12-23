import csv
from pathlib import Path

import pytest
from test_policy import item, make_facts

from expense_pipeline.evaluate import compare
from expense_pipeline.gemini import GeminiError
from expense_pipeline.loader import load_claims, load_policy
from expense_pipeline.pipeline import COLUMNS, PipelineError, run, save_results

DATA = Path(__file__).parent.parent / "data"
CLAIMS = load_claims(DATA / "claims.csv")[:3]
POLICY = load_policy(DATA / "policy.json")


class FakeExtractor:
    def __init__(self, failing_ids):
        self.failing_ids = failing_ids

    def extract(self, claim, document):
        if claim.id in self.failing_ids:
            raise GeminiError("HTTP 503")
        return make_facts(item(claim.amount_eur, "services"), document_number=str(claim.id))


def test_one_failed_document_does_not_stop_the_run(tmp_path):
    results = run(CLAIMS, DATA / "documents", POLICY, FakeExtractor({2}))
    save_results(results, tmp_path / "results.csv")
    with (tmp_path / "results.csv").open(encoding="utf-8", newline="") as file:
        rows = list(csv.DictReader(file))
    assert list(rows[0]) == COLUMNS
    assert [row["decision"] for row in rows] == ["APPROVED", "MANUAL_REVIEW", "APPROVED"]
    assert rows[1]["amount_eur"] == "480.00"
    assert "could not be processed" in rows[1]["reasoning"]


def test_run_stops_when_nothing_could_be_read():
    with pytest.raises(PipelineError, match="HTTP 503"):
        run(CLAIMS, DATA / "documents", POLICY, FakeExtractor({1, 2, 3}))


def test_compare_lists_every_difference():
    expected = {"1": {"category": "meal", "amount_eur": "5.00", "decision": "APPROVED"}}
    actual = {"1": {"category": "meal", "amount_eur": "5.00", "decision": "REJECTED"}}
    assert compare(expected, expected) == []
    assert compare(expected, actual) == ["claim 1: decision is REJECTED, expected APPROVED"]
