from fastapi import APIRouter

from app.api.v1.routes import (
    ai_demo,
    asset_tokens,
    audit_log,
    auth,
    billing,
    companies,
    crypto_payments,
    customers,
    dispatch,
    estimates,
    field_app,
    geocode_admin,
    health,
    inventory,
    invoices,
    jobs,
    marketing_events,
    marketing_leads,
    messages,
    portal,
    public,
    purchase_orders,
    reports,
    slip_reservations,
    slips,
    sms_webhooks,
    stripe_webhooks,
    users,
    vendors,
    vessels,
)

api_router = APIRouter(prefix="/api/v1")
api_router.include_router(health.router, tags=["health"])
api_router.include_router(auth.router)
api_router.include_router(companies.router)
api_router.include_router(users.router)
api_router.include_router(audit_log.router)
api_router.include_router(customers.router)
api_router.include_router(vessels.router)
api_router.include_router(jobs.router)
api_router.include_router(field_app.router)
api_router.include_router(dispatch.router)
api_router.include_router(inventory.router, tags=["inventory"])
api_router.include_router(vendors.router)
api_router.include_router(purchase_orders.router)
api_router.include_router(slips.router)
api_router.include_router(slip_reservations.router)
api_router.include_router(estimates.router)
api_router.include_router(invoices.router)
api_router.include_router(crypto_payments.router, tags=["crypto-payments"])
api_router.include_router(asset_tokens.router)
api_router.include_router(billing.router)
api_router.include_router(reports.router)
api_router.include_router(public.router, tags=["public"])
api_router.include_router(ai_demo.router, tags=["public", "ai-demo"])
api_router.include_router(marketing_events.router, tags=["public", "marketing-events"])
api_router.include_router(marketing_leads.router, tags=["public", "marketing-leads"])
api_router.include_router(portal.router)
api_router.include_router(messages.router)
api_router.include_router(stripe_webhooks.router, tags=["webhooks"])
api_router.include_router(sms_webhooks.router, tags=["webhooks"])
api_router.include_router(geocode_admin.router)
