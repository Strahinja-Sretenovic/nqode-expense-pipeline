"""Apply the expense policy to the facts of a document. Plain code, so every decision is repeatable."""

from collections import defaultdict
from dataclasses import dataclass
from decimal import Decimal

from expense_pipeline.models import (
    Category, Claim, Decision, DocumentFacts, DocumentType, LineItem, Policy, Purpose, TransportType,
)

PURCHASES = (Category.EQUIPMENT, Category.SOFTWARE, Category.SERVICES)


@dataclass(frozen=True)
class Finding:
    """One policy rule that applies to the claim. `check` tells a reviewer what to look at."""

    decision: Decision
    fact: str
    check: str = ""


@dataclass(frozen=True)
class Result:
    id: int
    category: Category
    amount_eur: Decimal
    decision: Decision
    reasoning: str


def review(claim: Claim, facts: DocumentFacts, duplicate_ids: list[int], policy: Policy) -> Result:
    """Decide one claim. `duplicate_ids` are the other claims with the same document."""
    # Rules that always need a person come first, whatever else is wrong with the claim.
    findings = _must_be_reviewed(claim, facts, duplicate_ids)
    amount = claim.amount_eur if facts.currency.upper() != "EUR" else facts.total
    if not findings:
        found = _general_rules(claim, facts) + _limits(facts, policy)
        rejections = [finding for finding in found if finding.decision == Decision.REJECTED]
        findings = rejections or [finding for finding in found if finding.decision == Decision.MANUAL_REVIEW]

    if findings:
        decision, reasoning = findings[0].decision, _explain(findings, facts)
    else:
        decision, reasoning = Decision.APPROVED, _explain_approval(facts, policy)
    return Result(claim.id, main_category(facts.items), amount, decision, reasoning)


def not_readable(claim: Claim, error: Exception) -> Result:
    """Result for a document the AI could not read: a person takes over, the run continues."""
    reasoning = (f"The document could not be processed automatically ({error}). "
                 f"Reviewer should check the whole document, the amount shown here is the claimed one.")
    return Result(claim.id, Category.OTHER, claim.amount_eur, Decision.MANUAL_REVIEW, reasoning)


def find_duplicates(facts_by_claim: dict[int, DocumentFacts]) -> dict[int, list[int]]:
    """For every claim, list the other claims with the same vendor and document number."""
    groups = defaultdict(list)
    for claim_id, facts in facts_by_claim.items():
        if facts.document_number.strip():
            groups[_normalize(facts.vendor), _normalize(facts.document_number)].append(claim_id)
    return {claim_id: [other for other in ids if other != claim_id] for ids in groups.values() for claim_id in ids}


def main_category(items: list[LineItem]) -> Category:
    totals = _totals(items)
    return max(totals, key=lambda category: abs(totals[category]))


def _must_be_reviewed(claim: Claim, facts: DocumentFacts, duplicate_ids: list[int]) -> list[Finding]:
    findings = []
    if duplicate_ids:
        others = ", ".join(str(claim_id) for claim_id in duplicate_ids)
        findings.append(_review(
            f"document {facts.document_number} from {facts.vendor} was also submitted in claim {others}",
            "which one of these claims is valid, so the expense is paid only once"))
    if facts.total < 0 or facts.document_type == DocumentType.CREDIT_NOTE:
        findings.append(_review(
            f"this is a credit note for {_eur(facts.total)}",
            "whether the original purchase was reimbursed and has to be offset"))
    if facts.currency.upper() != "EUR":
        findings.append(_review(
            f"the document is in {facts.currency}, for {facts.total:.2f}",
            f"the exchange rate and the claimed {_eur(claim.amount_eur)}"))
    return findings


def _general_rules(claim: Claim, facts: DocumentFacts) -> list[Finding]:
    findings = []
    if claim.amount_eur != facts.total:
        findings.append(_reject(
            f"the claimed amount of {_eur(claim.amount_eur)} does not match the document total of {_eur(facts.total)}, "
            f"so the claim has to be submitted again with the correct amount"))
    findings += _not_reimbursed(facts, [item for item in facts.items if item.is_alcohol], "alcohol")
    findings += _not_reimbursed(facts, [item for item in facts.items if item.is_personal], "personal expenses")
    if facts.purpose != Purpose.CLEAR and not _is_public_transport(facts):
        fact = facts.purpose_explanation.strip().rstrip(".")
        if findings and fact.startswith("The "):
            fact = f"the {fact[4:]}"  # it continues a sentence
        if facts.purpose == Purpose.CONTRADICTED:
            findings.append(_review(fact, "with the employee what the expense was really for"))
        else:
            findings.append(_review(fact, "with the employee what was bought and for which business purpose"))
    return findings


def _not_reimbursed(facts: DocumentFacts, items: list[LineItem], label: str) -> list[Finding]:
    """Reject when the whole document is not reimbursable, otherwise a person decides on the rest."""
    if not items:
        return []
    names = ", ".join(item.description for item in items)
    if len(items) == len(facts.items):
        return [_reject(f"the document contains only {label} ({names}), which the policy does not reimburse")]
    amount = sum(item.amount for item in items)
    return [_review(f"the document includes {label} ({names}) for {_eur(amount)}, which is not reimbursed",
                    f"whether the remaining {_eur(facts.total - amount)} can be paid")]


def _limits(facts: DocumentFacts, policy: Policy) -> list[Finding]:
    """Each limit applies to its own part of the document, e.g. hotel room and hotel dinner separately."""
    limits, totals, findings = policy.limits, _totals(facts.items), []

    meals = totals.get(Category.MEAL, Decimal(0))
    if facts.is_client_meal and meals > limits.client_meal_eur:
        findings.append(_reject(
            f"the meal costs {_eur(meals)}, over the {_eur(limits.client_meal_eur)} limit for a meal with a client"))
    elif facts.is_client_meal and meals > limits.meal_eur and not facts.client_name.strip():
        findings.append(_review(f"a client meal of {_eur(meals)} has no client name", "who the client was"))
    elif not facts.is_client_meal and meals > limits.meal_eur:
        findings.append(_reject(
            f"the meal costs {_eur(meals)}, over the {_eur(limits.meal_eur)} limit for a meal without a client"))

    stay = totals.get(Category.ACCOMMODATION, Decimal(0))
    if stay and facts.nights < 1:
        findings.append(_review("the number of hotel nights is not stated", "the price per night"))
    elif stay and stay / facts.nights > limits.accommodation_per_night_eur:
        findings.append(_reject(
            f"accommodation costs {_eur(stay / facts.nights)} per night, over the "
            f"{_eur(limits.accommodation_per_night_eur)} limit"))

    purchases = sum(totals.get(category, Decimal(0)) for category in PURCHASES)
    if purchases > limits.purchase_without_review_eur:
        findings.append(_review(
            f"equipment, software and services cost {_eur(purchases)}, over the "
            f"{_eur(limits.purchase_without_review_eur)} limit for automatic approval",
            "whether the purchase was needed and approved in advance"))

    if Category.OTHER in totals and facts.purpose == Purpose.CLEAR:
        findings.append(_review(
            f"{_eur(totals[Category.OTHER])} is for items outside the policy categories",
            "what these items are and whether they can be reimbursed"))
    return findings


def _explain(findings: list[Finding], facts: DocumentFacts) -> str:
    sentences = [_sentence("; ".join(finding.fact for finding in findings))]
    if findings[0].decision == Decision.MANUAL_REVIEW:
        sentences.append(_sentence("Reviewer should check " + ", and ".join(finding.check for finding in findings)))
    elif facts.purpose == Purpose.CONTRADICTED:
        sentences.append(_sentence(facts.purpose_explanation))
    return " ".join(sentences)


def _explain_approval(facts: DocumentFacts, policy: Policy) -> str:
    limits, totals, reasons = policy.limits, _totals(facts.items), []
    for category, amount in totals.items():
        if category == Category.MEAL and facts.is_client_meal and facts.client_name.strip():
            reasons.append(f"meal with client {facts.client_name} for {_eur(amount)} is within the "
                           f"{_eur(limits.client_meal_eur)} limit")
        elif category == Category.MEAL:
            reasons.append(f"meal for {_eur(amount)} is within the {_eur(limits.meal_eur)} limit")
        elif category == Category.ACCOMMODATION:
            reasons.append(f"accommodation for {_eur(amount / facts.nights)} per night is within the "
                           f"{_eur(limits.accommodation_per_night_eur)} limit")
        elif category == Category.TRANSPORT and _is_public_transport(facts):
            reasons.append(f"public transport for {_eur(amount)} is always approved")
        elif category == Category.TRANSPORT:
            reasons.append(f"transport for {_eur(amount)} is for business")
    purchases = [category for category in PURCHASES if category in totals]
    if purchases:
        amount = sum(totals[category] for category in purchases)
        reasons.append(f"{' and '.join(purchases)} for {_eur(amount)} is within the "
                       f"{_eur(limits.purchase_without_review_eur)} limit for automatic approval")
    return f"{_sentence('; '.join(reasons))} {_sentence(facts.purpose_explanation)}"


def _is_public_transport(facts: DocumentFacts) -> bool:
    return (facts.transport_type == TransportType.PUBLIC
            and all(item.category == Category.TRANSPORT for item in facts.items))


def _totals(items: list[LineItem]) -> dict[Category, Decimal]:
    totals = defaultdict(Decimal)
    for item in items:
        totals[item.category] += item.amount
    return dict(totals)


def _review(fact: str, check: str) -> Finding:
    return Finding(Decision.MANUAL_REVIEW, fact, check)


def _reject(fact: str) -> Finding:
    return Finding(Decision.REJECTED, fact)


def _normalize(value: str) -> str:
    return "".join(char for char in value.casefold() if char.isalnum())


def _eur(amount: Decimal) -> str:
    return f"{amount:.2f} EUR"


def _sentence(text: str) -> str:
    text = text.strip().rstrip(".")
    return f"{text[:1].upper()}{text[1:]}."
