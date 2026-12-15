"""Wire contracts for the operator-run referral pilot."""
from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

Label = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
Terms = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
Reference = Annotated[
    str, StringConstraints(strip_whitespace=True, pattern=r"^[a-zA-Z0-9][a-zA-Z0-9_-]{2,79}$")
]
Money = Annotated[int, Field(strict=True, ge=0, le=100_000_000)]
Code = Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^[0-9a-fA-F]{20}$")]
Cohort = Literal["offer", "holdout"]
Outcome = Literal["purchase", "no_purchase"]


class PilotInput(BaseModel):
    model_config = ConfigDict(extra="forbid")


class OfferCreate(PilotInput):
    title: Label
    partner_name: Label
    partner_terms: Terms
    price_cents: Money


class OfferOut(OfferCreate):
    id: UUID
    created_at: datetime
    status: Literal["draft", "approved", "closed"]


class BookingLookup(PilotInput):
    booking_reference: Reference


class BookingEnroll(BookingLookup):
    customer_opted_in: Annotated[bool, Field(strict=True)]


class BookingOut(BaseModel):
    id: UUID
    cohort: Cohort
    referral_code: str | None
    outcome: Outcome | None
    revenue_cents: int
    direct_cost_cents: int
    redeemed: bool


class OutcomeRecord(PilotInput):
    outcome: Outcome
    revenue_cents: Money = 0
    direct_cost_cents: Money = 0
    redeemed_code: Code | None = None

    @model_validator(mode="after")
    def validate_no_purchase(self):
        if self.outcome == "no_purchase" and (
            self.revenue_cents or self.direct_cost_cents or self.redeemed_code
        ):
            raise ValueError("A no-purchase outcome cannot include a sale, costs, or a code.")
        return self


class CohortSummary(BaseModel):
    enrolled: int = 0
    reconciled: int = 0
    purchases: int = 0
    revenue_cents: int = 0
    gross_profit_cents: int = 0
    redemptions: int = 0
    redeemed_revenue_cents: int = 0


class OfferSummary(BaseModel):
    offer: CohortSummary = Field(default_factory=CohortSummary)
    holdout: CohortSummary = Field(default_factory=CohortSummary)
