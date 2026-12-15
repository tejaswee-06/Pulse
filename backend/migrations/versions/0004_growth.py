"""Growth layer: subscriptions, usage limits, merchant referrals, unified rewards, expenses, merchant network.

Revision ID: 0004_growth
Revises: 0003_assurance
"""
from alembic import op

revision = "0004_growth"
down_revision = "0003_assurance"
branch_labels = None
depends_on = None

NEW_TABLES = ("merchant_subscription", "subscription_event", "usage_counter", "referral_code", "merchant_referral",
              "loyalty_program", "reward_offer", "loyalty_ledger", "merchant_expense", "network_profile",
              "partnership")


def upgrade() -> None:
    # Additive only: no existing table or merchant data is altered or dropped.
    from app.database import Base
    from app import models  # noqa: F401
    bind = op.get_bind()
    Base.metadata.create_all(bind=bind, tables=[Base.metadata.tables[n] for n in NEW_TABLES], checkfirst=True)


def downgrade() -> None:
    for name in reversed(NEW_TABLES):
        op.drop_table(name)
