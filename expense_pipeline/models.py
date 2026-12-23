"""Data types shared by the pipeline stages."""

from datetime import date
from decimal import Decimal
from enum import StrEnum

from pydantic import BaseModel


class Category(StrEnum):
    MEAL = "meal"
    TRANSPORT = "transport"
    ACCOMMODATION = "accommodation"
    EQUIPMENT = "equipment"
    SOFTWARE = "software"
    SERVICES = "services"
    OTHER = "other"


class Decision(StrEnum):
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    MANUAL_REVIEW = "MANUAL_REVIEW"


class Claim(BaseModel):
    """One row of claims.csv."""

    id: int
    employee: str
    submitted_date: date
    amount_eur: Decimal
    description: str
    document: str


class Limits(BaseModel):
    meal_eur: Decimal
    client_meal_eur: Decimal
    accommodation_per_night_eur: Decimal
    purchase_without_review_eur: Decimal


class Policy(BaseModel):
    limits: Limits
    rules: list[str]


class DocumentType(StrEnum):
    INVOICE = "invoice"
    RECEIPT = "receipt"
    TICKET = "ticket"
    CREDIT_NOTE = "credit_note"


class TransportType(StrEnum):
    NONE = "none"
    PUBLIC = "public"
    TAXI = "taxi"
    OTHER = "other"


class Purpose(StrEnum):
    CLEAR = "clear"
    UNCLEAR = "unclear"
    CONTRADICTED = "contradicted"


class LineItem(BaseModel):
    description: str
    amount: Decimal
    category: Category
    is_alcohol: bool
    is_personal: bool


class DocumentFacts(BaseModel):
    """What the AI model reads from one document. It holds facts and judgements, never a decision."""

    vendor: str
    document_number: str
    document_type: DocumentType
    currency: str
    items: list[LineItem]
    total: Decimal
    nights: int
    transport_type: TransportType
    is_client_meal: bool
    client_name: str
    purpose_explanation: str
    purpose: Purpose
