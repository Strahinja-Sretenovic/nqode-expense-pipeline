import json
from pathlib import Path

import pytest

from expense_pipeline.extraction import ExtractionError, FactExtractor
from expense_pipeline.loader import load_claims, load_policy

DATA = Path(__file__).parent.parent / "data"
CLAIM = next(claim for claim in load_claims(DATA / "claims.csv") if claim.id == 13)
DOCUMENT = DATA / "documents" / CLAIM.document


def answer(amount=10.0, total=10.0):
    return json.dumps({
        "vendor": "AutoLinija Sever d.o.o.", "document_number": "79254/2026", "document_type": "ticket",
        "currency": "EUR", "total": total, "nights": 0, "transport_type": "public",
        "is_client_meal": False, "client_name": "", "purpose": "clear", "purpose_explanation": "Airport bus.",
        "items": [{"description": "Ticket", "amount": amount, "category": "transport",
                   "is_alcohol": False, "is_personal": False}],
    })


class FakeClient:
    models = ["fake"]

    def __init__(self, *answers):
        self.answers = list(answers)
        self.requests = []

    def generate_json(self, system_prompt, parts, schema):
        self.requests.append(parts)
        return self.answers.pop(0)


def make_extractor(client, cache_dir=None):
    return FactExtractor(client, load_policy(DATA / "policy.json"), cache_dir)


def test_wrong_total_is_rejected_and_asked_again():
    client = FakeClient(answer(total=30.0), answer())
    assert make_extractor(client).extract(CLAIM, DOCUMENT).total == 10
    assert "previous answer was wrong" in client.requests[1][-1]["text"]


def test_invented_total_is_never_accepted():
    client = FakeClient(answer(30.0, 30.0), answer(30.0, 30.0))
    with pytest.raises(ExtractionError, match="not printed in the document"):
        make_extractor(client).extract(CLAIM, DOCUMENT)


def test_claimed_amount_is_not_shown_to_the_model():
    client = FakeClient(answer())
    make_extractor(client).extract(CLAIM, DOCUMENT)
    assert "30.00" not in str(client.requests)


def test_second_run_uses_the_cache(tmp_path):
    client = FakeClient(answer())
    first = make_extractor(client, tmp_path).extract(CLAIM, DOCUMENT)
    assert make_extractor(client, tmp_path).extract(CLAIM, DOCUMENT) == first
    assert len(client.requests) == 1
