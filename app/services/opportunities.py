"""Manual, opt-in referral pilot; no outbound delivery or external customer data."""
import hashlib
import hmac
import secrets
from uuid import UUID, uuid4

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.config import settings
from app.schemas.opportunities import (
    BookingOut,
    CohortSummary,
    OfferCreate,
    OfferOut,
    OfferSummary,
    OutcomeRecord,
)
from app.services.crud import Conflict, NotFound, ValidationFailed

_OFFER_COLUMNS = """
    id, title, partner_name, partner_terms, price_cents, created_at,
    CASE WHEN closed_at IS NOT NULL THEN 'closed'
         WHEN approved_at IS NOT NULL THEN 'approved' ELSE 'draft' END AS status
"""
_BOOKING_COLUMNS = """
    id, cohort, referral_code, outcome, revenue_cents, direct_cost_cents, redeemed
"""


def list_offers(db: Session, company_id: UUID) -> list[OfferOut]:
    rows = db.execute(text(f"""
        SELECT {_OFFER_COLUMNS} FROM opportunity_offers
        WHERE company_id = :cid ORDER BY created_at DESC, id
    """), {"cid": company_id}).mappings()
    return [OfferOut.model_validate(row) for row in rows]


def create_offer(db: Session, company_id: UUID, body: OfferCreate) -> OfferOut:
    row = db.execute(text(f"""
        INSERT INTO opportunity_offers (id, company_id, title, partner_name,
            partner_terms, price_cents)
        VALUES (:id, :cid, :title, :partner_name, :partner_terms, :price_cents)
        RETURNING {_OFFER_COLUMNS}
    """), {"id": uuid4(), "cid": company_id, **body.model_dump()}).mappings().one()
    result = OfferOut.model_validate(row)
    db.commit()
    return result


def _offer(db: Session, company_id: UUID, offer_id: UUID, *, lock: bool = False) -> OfferOut:
    lock_clause = "FOR UPDATE" if lock else ""
    row = db.execute(text(f"""
        SELECT {_OFFER_COLUMNS} FROM opportunity_offers
        WHERE company_id = :cid AND id = :oid {lock_clause}
    """), {"cid": company_id, "oid": offer_id}).mappings().one_or_none()
    if row is None:
        raise NotFound("Offer not found.")
    return OfferOut.model_validate(row)


def change_offer_status(
    db: Session, company_id: UUID, actor_id: UUID, offer_id: UUID, *, close: bool,
) -> OfferOut:
    offer = _offer(db, company_id, offer_id, lock=True)
    if offer.status == ("closed" if close else "approved"):
        return offer
    if close and offer.status != "approved":
        raise Conflict("Only approved offers can be closed.")
    if not close and offer.status != "draft":
        raise Conflict("Closed offers cannot be reopened.")
    assignment = "closed_at = now()" if close else "approved_at = now(), approved_by = :actor"
    row = db.execute(text(f"""
        UPDATE opportunity_offers SET {assignment}
        WHERE company_id = :cid AND id = :oid RETURNING {_OFFER_COLUMNS}
    """), {"cid": company_id, "oid": offer_id, "actor": actor_id}).mappings().one()
    result = OfferOut.model_validate(row)
    db.commit()
    return result


def _booking_key(company_id: UUID, offer_id: UUID, booking_reference: str) -> dict:
    # Separate domain and scope; never persist or return the original reference.
    message = f"opportunity-booking-v1:{company_id}:{offer_id}:{booking_reference}".encode()
    digest = hmac.new(settings.jwt_secret.encode(), message, hashlib.sha256).hexdigest()
    return {"cid": company_id, "oid": offer_id, "digest": digest}


def _find_booking(db: Session, key: dict) -> BookingOut | None:
    row = db.execute(text(f"""
        SELECT {_BOOKING_COLUMNS} FROM opportunity_bookings
        WHERE company_id = :cid AND offer_id = :oid AND booking_digest = :digest
    """), key).mappings().one_or_none()
    return BookingOut.model_validate(row) if row is not None else None


def lookup_booking(
    db: Session, company_id: UUID, offer_id: UUID, booking_reference: str,
) -> BookingOut:
    _offer(db, company_id, offer_id)
    booking = _find_booking(db, _booking_key(company_id, offer_id, booking_reference))
    if booking is None:
        raise NotFound("No pilot booking found for that reference.")
    return booking


def enroll(
    db: Session, company_id: UUID, actor_id: UUID, offer_id: UUID,
    booking_reference: str, customer_opted_in: bool,
) -> BookingOut:
    # The offer lock serializes close/enroll and concurrent retries.
    offer = _offer(db, company_id, offer_id, lock=True)
    if offer.status != "approved":
        raise Conflict("Bookings can only be enrolled while the offer is approved and open.")
    if not customer_opted_in:
        raise ValidationFailed("Record the customer's opt-in before enrollment.")
    key = _booking_key(company_id, offer_id, booking_reference)
    existing = _find_booking(db, key)
    if existing is not None:
        return existing
    is_offer = secrets.randbelow(2) == 0
    row = db.execute(text(f"""
        INSERT INTO opportunity_bookings (id, company_id, offer_id, booking_digest,
            consent_recorded_by, cohort, referral_code)
        VALUES (:id, :cid, :oid, :digest, :actor, :cohort, :code)
        RETURNING {_BOOKING_COLUMNS}
    """), {
        **key, "id": uuid4(), "actor": actor_id,
        "cohort": "offer" if is_offer else "holdout",
        "code": secrets.token_hex(10) if is_offer else None,
    }).mappings().one()
    result = BookingOut.model_validate(row)
    db.commit()
    return result


def record_outcome(
    db: Session, company_id: UUID, actor_id: UUID, offer_id: UUID,
    booking_id: UUID, body: OutcomeRecord,
) -> BookingOut:
    key = {"cid": company_id, "oid": offer_id, "id": booking_id}
    row = db.execute(text("""
        SELECT referral_code FROM opportunity_bookings
        WHERE company_id = :cid AND offer_id = :oid AND id = :id FOR UPDATE
    """), key).mappings().one_or_none()
    if row is None:
        raise NotFound("Pilot booking not found.")
    if body.redeemed_code and (
        row["referral_code"] is None
        or not hmac.compare_digest(row["referral_code"], body.redeemed_code.lower())
    ):
        raise ValidationFailed("That referral code does not match this booking.")
    updated = db.execute(text(f"""
        UPDATE opportunity_bookings SET outcome = :outcome, revenue_cents = :revenue_cents,
            direct_cost_cents = :direct_cost_cents, redeemed = :redeemed,
            reconciled_at = now(), reconciled_by = :actor
        WHERE company_id = :cid AND offer_id = :oid AND id = :id
        RETURNING {_BOOKING_COLUMNS}
    """), {
        **key, **body.model_dump(exclude={"redeemed_code"}),
        "redeemed": body.redeemed_code is not None, "actor": actor_id,
    }).mappings().one()
    result = BookingOut.model_validate(updated)
    db.commit()
    return result


def summarize(db: Session, company_id: UUID, offer_id: UUID) -> OfferSummary:
    _offer(db, company_id, offer_id)
    rows = db.execute(text("""
        SELECT cohort,
            count(*) AS enrolled,
            count(outcome) AS reconciled,
            count(*) FILTER (WHERE outcome = 'purchase') AS purchases,
            sum(revenue_cents) AS revenue_cents,
            sum(revenue_cents - direct_cost_cents) AS gross_profit_cents,
            count(*) FILTER (WHERE redeemed) AS redemptions,
            coalesce(sum(revenue_cents) FILTER (WHERE redeemed), 0) AS redeemed_revenue_cents
        FROM opportunity_bookings WHERE company_id = :cid AND offer_id = :oid GROUP BY cohort
    """), {"cid": company_id, "oid": offer_id}).mappings()
    return OfferSummary(**{row["cohort"]: CohortSummary.model_validate(row) for row in rows})
