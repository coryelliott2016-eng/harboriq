"""Staff-only routes for the Opportunity Engine pilot."""
from uuid import UUID

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import get_db, require_admin, require_operations
from app.api.errors import http_errors
from app.schemas.opportunities import (
    BookingEnroll,
    BookingLookup,
    BookingOut,
    OfferCreate,
    OfferOut,
    OfferSummary,
    OutcomeRecord,
)
from app.services import opportunities as service
from app.services.auth import AuthenticatedUser

router = APIRouter(prefix="/opportunity-offers", tags=["opportunity-engine"])


@router.get("", response_model=list[OfferOut])
def list_offers(db: Session = Depends(get_db), actor: AuthenticatedUser = Depends(require_operations)):
    return service.list_offers(db, actor.company_id)


@router.post("", response_model=OfferOut, status_code=201)
def create_offer(
    body: OfferCreate, db: Session = Depends(get_db),
    actor: AuthenticatedUser = Depends(require_operations),
):
    return service.create_offer(db, actor.company_id, body)


@router.post("/{offer_id}/approve", response_model=OfferOut)
def approve_offer(
    offer_id: UUID, db: Session = Depends(get_db),
    actor: AuthenticatedUser = Depends(require_admin),
):
    with http_errors():
        return service.change_offer_status(db, actor.company_id, actor.id, offer_id, close=False)


@router.post("/{offer_id}/close", response_model=OfferOut)
def close_offer(
    offer_id: UUID, db: Session = Depends(get_db),
    actor: AuthenticatedUser = Depends(require_admin),
):
    with http_errors():
        return service.change_offer_status(db, actor.company_id, actor.id, offer_id, close=True)


@router.get("/{offer_id}/summary", response_model=OfferSummary)
def summary(
    offer_id: UUID, db: Session = Depends(get_db),
    actor: AuthenticatedUser = Depends(require_operations),
):
    with http_errors():
        return service.summarize(db, actor.company_id, offer_id)


@router.post("/{offer_id}/bookings", response_model=BookingOut)
def enroll_booking(
    offer_id: UUID, body: BookingEnroll, db: Session = Depends(get_db),
    actor: AuthenticatedUser = Depends(require_operations),
):
    with http_errors():
        return service.enroll(
            db, actor.company_id, actor.id, offer_id, body.booking_reference, body.customer_opted_in,
        )


@router.post("/{offer_id}/bookings/lookup", response_model=BookingOut)
def lookup_booking(
    offer_id: UUID, body: BookingLookup, db: Session = Depends(get_db),
    actor: AuthenticatedUser = Depends(require_operations),
):
    with http_errors():
        return service.lookup_booking(db, actor.company_id, offer_id, body.booking_reference)


@router.put("/{offer_id}/bookings/{booking_id}/outcome", response_model=BookingOut)
def record_outcome(
    offer_id: UUID, booking_id: UUID, body: OutcomeRecord, db: Session = Depends(get_db),
    actor: AuthenticatedUser = Depends(require_operations),
):
    with http_errors():
        return service.record_outcome(db, actor.company_id, actor.id, offer_id, booking_id, body)
