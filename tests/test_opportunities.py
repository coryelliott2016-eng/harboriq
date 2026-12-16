from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from sqlalchemy import text

from app.db.tenant import set_tenant
from tests.conftest import auth_headers, invite, signup

BASE = "/api/v1/opportunity-offers"
DRAFT = {
    "title": "Fishing-day kit", "partner_name": "Pilot tackle shop",
    "partner_terms": "Reserve a kit for pickup at the counter.", "price_cents": 2500,
}


def create(client, headers):
    response = client.post(BASE, headers=headers, json=DRAFT)
    assert response.status_code == 201, response.text
    result = response.json()
    assert result["status"] == "draft"
    return f"{BASE}/{result['id']}"


def enroll(client, headers, url, reference, consent=True):
    return client.post(f"{url}/bookings", headers=headers, json={
        "booking_reference": reference, "customer_opted_in": consent,
    })


def record(client, headers, url, booking, **body):
    return client.put(f"{url}/bookings/{booking['id']}/outcome", headers=headers, json=body)


def test_approval_consent_holdout_and_attribution(client, monkeypatch):
    headers = auth_headers(signup(client))
    url = create(client, headers)
    assert enroll(client, headers, url, "reserve-001").status_code == 409
    assert client.post(f"{url}/approve", headers=headers).json()["status"] == "approved"
    assert enroll(client, headers, url, "reserve-001", consent=False).status_code == 422
    assert enroll(client, headers, url, "reserve-001", consent="true").status_code == 422
    assert enroll(client, headers, url, "person@example.com").status_code == 422
    cohorts = iter((0, 1, 0))
    monkeypatch.setattr("app.services.opportunities.secrets.randbelow", lambda _: next(cohorts))

    offered = enroll(client, headers, url, "reserve-001").json()
    assert offered["cohort"] == "offer" and len(offered["referral_code"]) == 20
    assert enroll(client, headers, url, "reserve-001").json() == offered
    control = enroll(client, headers, url, "reserve-002").json()
    assert control["cohort"] == "holdout" and control["referral_code"] is None
    ordinary = enroll(client, headers, url, "reserve-003").json()

    assert record(client, headers, url, control, outcome="purchase",
                  redeemed_code=offered["referral_code"]).status_code == 422
    assert record(client, headers, url, offered, outcome="no_purchase",
                  revenue_cents=100).status_code == 422
    assert record(client, headers, url, offered, outcome="purchase", revenue_cents=-1).status_code == 422
    assert record(client, headers, url, offered, outcome="purchase",
                  redeemed_code=ordinary["referral_code"]).status_code == 422
    assert record(client, headers, url, offered, outcome="purchase", revenue_cents=2300,
                  direct_cost_cents=850, redeemed_code=offered["referral_code"]).json()["redeemed"]
    assert record(client, headers, url, ordinary, outcome="purchase", revenue_cents=700,
                  direct_cost_cents=800).json()["redeemed"] is False
    assert client.post(f"{url}/close", headers=headers).json()["status"] == "closed"
    assert client.post(f"{url}/approve", headers=headers).status_code == 409
    assert enroll(client, headers, url, "reserve-004").status_code == 409
    assert record(client, headers, url, control, outcome="no_purchase").status_code == 200
    assert client.get(f"{url}/summary", headers=headers).json() == {
        "offer": {"enrolled": 2, "reconciled": 2, "purchases": 2, "revenue_cents": 3000,
                  "gross_profit_cents": 1350, "redemptions": 1, "redeemed_revenue_cents": 2300},
        "holdout": {"enrolled": 1, "reconciled": 1, "purchases": 0, "revenue_cents": 0,
                    "gross_profit_cents": 0, "redemptions": 0, "redeemed_revenue_cents": 0},
    }
    found = client.post(f"{url}/bookings/lookup", headers=headers,
                        json={"booking_reference": "reserve-001"}).json()
    assert found["id"] == offered["id"] and found["outcome"] == "purchase"
    assert "booking_reference" not in found and "booking_digest" not in found


def test_roles_and_tenant_isolation_in_api_and_db(client, app_db):
    owner = signup(client, company_name="Referral origin")
    owner_headers = auth_headers(owner)
    office_user = invite(client, owner, "office")
    office = auth_headers(office_user)
    technician = auth_headers(invite(client, owner, "technician"))
    second = signup(client, company_name="Unrelated operator")
    outside = auth_headers(second)
    url = create(client, office)

    assert client.get(BASE).status_code == 401
    assert client.get(BASE, headers=technician).status_code == 403
    assert client.post(BASE, headers=technician, json=DRAFT).status_code == 403
    assert client.post(f"{url}/approve", headers=office).status_code == 403
    assert client.post(f"{url}/approve", headers=owner_headers).status_code == 200
    booking = enroll(client, office, url, "tenant-ref").json()
    assert client.post(f"{url}/close", headers=office).status_code == 403

    assert client.get(BASE, headers=outside).json() == []
    assert client.get(f"{url}/summary", headers=outside).status_code == 404
    assert client.post(f"{url}/approve", headers=outside).status_code == 404
    assert enroll(client, outside, url, "tenant-ref").status_code == 404
    assert client.post(f"{url}/bookings/lookup", headers=outside,
                       json={"booking_reference": "tenant-ref"}).status_code == 404
    assert record(client, outside, url, booking, outcome="no_purchase").status_code == 404
    second_url = create(client, office)
    # Even within an authenticated workspace the outcome must match the specified offer.
    assert record(client, office, second_url, booking, outcome="no_purchase").status_code == 404
    create(client, outside)

    assert app_db.execute(text("SELECT count(*) FROM opportunity_offers")).scalar_one() == 0
    assert app_db.execute(text("SELECT count(*) FROM opportunity_bookings")).scalar_one() == 0
    set_tenant(app_db, second["user"]["company_id"])
    assert app_db.execute(text("SELECT count(*) FROM opportunity_offers")).scalar_one() == 1
    assert app_db.execute(text("SELECT count(*) FROM opportunity_bookings")).scalar_one() == 0
    set_tenant(app_db, owner["user"]["company_id"])
    digest, attestor = app_db.execute(
        text("SELECT booking_digest, consent_recorded_by FROM opportunity_bookings")
    ).one()
    assert len(digest) == 64 and "tenant-ref" not in digest
    assert str(attestor) == office_user["user"]["id"]


def test_concurrent_retries_assign_a_booking_once(client):
    headers = auth_headers(signup(client))
    url = create(client, headers)
    assert client.post(f"{url}/approve", headers=headers).status_code == 200
    barrier = Barrier(2, timeout=5)

    def request():
        barrier.wait()
        return enroll(client, headers, url, "same-booking")

    with ThreadPoolExecutor(max_workers=2) as pool:
        one, two = [future.result(timeout=15) for future in (pool.submit(request), pool.submit(request))]
    assert one.status_code == two.status_code == 200
    assert one.json() == two.json()
    results = client.get(f"{url}/summary", headers=headers).json()
    assert results["offer"]["enrolled"] + results["holdout"]["enrolled"] == 1
