from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from expense_pipeline.loader import load_policy
from expense_pipeline.models import Claim, DocumentFacts
from expense_pipeline.policy import find_duplicates, review

POLICY = load_policy(Path(__file__).parent.parent / "data" / "policy.json")


def item(amount, category, **flags):
    return {"description": f"{category} item", "amount": Decimal(str(amount)), "category": category,
            "is_alcohol": False, "is_personal": False} | flags


def make_facts(*items, **changes):
    values = {
        "vendor": "Vendor", "document_number": "1/2026", "document_type": "receipt", "currency": "EUR",
        "items": items, "total": sum(entry["amount"] for entry in items), "nights": 0, "transport_type": "none",
        "is_client_meal": False, "client_name": "", "purpose": "clear", "purpose_explanation": "It fits.",
    }
    return DocumentFacts(**values | changes)


def decide(facts, claimed=None, duplicates=()):
    claim = Claim(id=1, employee="Ana", submitted_date=date(2026, 12, 1), description="Work", document="a.pdf",
                  amount_eur=facts.total if claimed is None else Decimal(str(claimed)))
    return review(claim, facts, list(duplicates), POLICY)


CLIENT = {"is_client_meal": True, "client_name": "Beta Ltd"}


@pytest.mark.parametrize(("facts", "decision"), [
    (make_facts(item(30, "meal")), "APPROVED"),
    (make_facts(item(30.01, "meal")), "REJECTED"),
    (make_facts(item(80, "meal"), **CLIENT), "APPROVED"),
    (make_facts(item(80.01, "meal"), **CLIENT), "REJECTED"),
    (make_facts(item(50, "meal"), is_client_meal=True), "MANUAL_REVIEW"),
    (make_facts(item(240, "accommodation"), nights=2), "APPROVED"),
    (make_facts(item(240.02, "accommodation"), nights=2), "REJECTED"),
    (make_facts(item(100, "accommodation"), nights=0), "MANUAL_REVIEW"),
    (make_facts(item(200, "equipment")), "APPROVED"),
    (make_facts(item(200.01, "software")), "MANUAL_REVIEW"),
    (make_facts(item(150, "equipment"), item(60, "services")), "MANUAL_REVIEW"),
    (make_facts(item(10, "transport"), transport_type="public", purpose="unclear"), "APPROVED"),
    (make_facts(item(10, "transport"), transport_type="taxi"), "APPROVED"),
    (make_facts(item(10, "transport"), transport_type="taxi", purpose="contradicted"), "MANUAL_REVIEW"),
    (make_facts(item(10, "meal", is_alcohol=True)), "REJECTED"),
    (make_facts(item(10, "meal", is_alcohol=True), item(5, "meal")), "MANUAL_REVIEW"),
    (make_facts(item(10, "other", is_personal=True)), "REJECTED"),
    (make_facts(item(10, "services"), purpose="unclear"), "MANUAL_REVIEW"),
    (make_facts(item(10, "other")), "MANUAL_REVIEW"),
    (make_facts(item(-10, "software"), document_type="credit_note"), "MANUAL_REVIEW"),
    (make_facts(item(10, "meal"), currency="USD"), "MANUAL_REVIEW"),
])
def test_policy_rules(facts, decision):
    assert decide(facts).decision == decision


def test_each_part_of_a_hotel_invoice_has_its_own_limit():
    facts = make_facts(item(110, "accommodation"), item(20, "meal"), item(10, "transport"), nights=1)
    result = decide(facts)
    assert (result.decision, result.category, result.amount_eur) == ("APPROVED", "accommodation", 140)


def test_amount_mismatch_is_rejected_and_reports_the_document_amount():
    result = decide(make_facts(item(10, "transport"), transport_type="public"), claimed=30)
    assert (result.decision, result.amount_eur) == ("REJECTED", 10)
    assert "30.00 EUR does not match" in result.reasoning


def test_duplicate_goes_to_review_even_when_another_rule_would_reject():
    result = decide(make_facts(item(95, "meal")), duplicates=[8])
    assert result.decision == "MANUAL_REVIEW"
    assert "claim 8" in result.reasoning


def test_manual_review_says_what_to_check():
    assert "Reviewer should check" in decide(make_facts(item(480, "software"))).reasoning


def test_duplicates_need_the_same_vendor_and_number():
    facts = {
        1: make_facts(item(1, "meal"), vendor="Kod Lale"),
        2: make_facts(item(1, "meal"), vendor="KOD LALE "),
        3: make_facts(item(1, "meal"), vendor="Other"),
        4: make_facts(item(1, "meal"), document_number=""),
        5: make_facts(item(1, "meal"), document_number=""),
    }
    assert find_duplicates(facts) == {1: [2], 2: [1], 3: []}
