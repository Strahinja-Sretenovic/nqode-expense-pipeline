from decimal import Decimal
from pathlib import Path

from expense_pipeline.loader import load_claims, load_policy, read_document_text

DATA = Path(__file__).parent.parent / "data"


def test_every_claim_has_a_readable_document():
    claims = load_claims(DATA / "claims.csv")
    assert len(claims) == 40
    for claim in claims:
        assert "TOTAL" in read_document_text(DATA / "documents" / claim.document)


def test_claims_keep_names_and_negative_amounts():
    claims = {claim.id: claim for claim in load_claims(DATA / "claims.csv")}
    assert claims[2].employee == "Đorđe"
    assert claims[15].amount_eur == Decimal("-20.00")


def test_policy_has_all_rules():
    policy = load_policy(DATA / "policy.json")
    assert len(policy.rules) == 10
    assert policy.limits.meal_eur == 30
