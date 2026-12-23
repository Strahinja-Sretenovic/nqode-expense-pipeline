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
