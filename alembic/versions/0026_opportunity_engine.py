"""Add the tenant-scoped Opportunity Engine pilot ledger.

Revision ID: 0026
Revises: 0025
"""
from alembic import op

revision = "0026"
down_revision = "0025"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE opportunity_offers (
            id uuid PRIMARY KEY,
            company_id uuid NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
            title varchar(120) NOT NULL,
            partner_name varchar(120) NOT NULL,
            partner_terms varchar(500) NOT NULL,
            price_cents integer NOT NULL CHECK (price_cents BETWEEN 0 AND 100000000),
            created_at timestamptz NOT NULL DEFAULT now(),
            approved_at timestamptz,
            approved_by uuid,
            closed_at timestamptz,
            UNIQUE (company_id, id),
            CHECK ((approved_at IS NULL) = (approved_by IS NULL)),
            CHECK (closed_at IS NULL OR approved_at IS NOT NULL)
        )
    """)
    op.execute("""
        CREATE TABLE opportunity_bookings (
            id uuid PRIMARY KEY,
            company_id uuid NOT NULL,
            offer_id uuid NOT NULL,
            booking_digest varchar(64) NOT NULL,
            consent_recorded_at timestamptz NOT NULL DEFAULT now(),
            consent_recorded_by uuid NOT NULL,
            cohort varchar(7) NOT NULL CHECK (cohort IN ('offer', 'holdout')),
            referral_code varchar(20) UNIQUE,
            outcome varchar(11) CHECK (outcome IN ('purchase', 'no_purchase')),
            revenue_cents integer NOT NULL DEFAULT 0 CHECK (revenue_cents BETWEEN 0 AND 100000000),
            direct_cost_cents integer NOT NULL DEFAULT 0
                CHECK (direct_cost_cents BETWEEN 0 AND 100000000),
            redeemed boolean NOT NULL DEFAULT false,
            reconciled_at timestamptz,
            reconciled_by uuid,
            FOREIGN KEY (company_id, offer_id)
                REFERENCES opportunity_offers(company_id, id) ON DELETE CASCADE,
            UNIQUE (company_id, offer_id, booking_digest),
            CHECK ((cohort = 'offer') = (referral_code IS NOT NULL)),
            CHECK ((outcome IS NULL) = (reconciled_at IS NULL)),
            CHECK ((outcome IS NULL) = (reconciled_by IS NULL)),
            CHECK (outcome IS NOT DISTINCT FROM 'purchase'
                OR (revenue_cents = 0 AND direct_cost_cents = 0)),
            CHECK (NOT redeemed OR (cohort = 'offer' AND outcome IS NOT DISTINCT FROM 'purchase'))
        )
    """)
    for table in ("opportunity_offers", "opportunity_bookings"):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(f"""
            CREATE POLICY tenant_isolation ON {table}
            USING (company_id = nullif(current_setting('app.current_company_id', true), '')::uuid)
            WITH CHECK (
                company_id = nullif(current_setting('app.current_company_id', true), '')::uuid
            )
        """)
        op.execute(f"REVOKE DELETE, TRUNCATE ON {table} FROM harboriq_app")
        op.execute(f"GRANT SELECT, INSERT, UPDATE ON {table} TO harboriq_app")


def downgrade() -> None:
    op.execute("DROP TABLE opportunity_bookings")
    op.execute("DROP TABLE opportunity_offers")
