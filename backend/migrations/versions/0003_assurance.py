"""Campaign assurance, merchant accounts/sessions, settings, audit log and P2 outcome feedback.

Revision ID: 0003_assurance
Revises: 0002_all_channels
"""
from alembic import op

revision = "0003_assurance"
down_revision = "0002_all_channels"
branch_labels = None
depends_on = None

NEW_TABLES = ("merchant_settings", "merchant_user", "user_session", "campaign", "campaign_exposure",
              "campaign_outcome_feedback", "audit_log")


def upgrade() -> None:
    # Additive only: no existing table or merchant data is altered or dropped.
    from app.database import Base
    from app import models  # noqa: F401
    bind = op.get_bind()
    Base.metadata.create_all(bind=bind, tables=[Base.metadata.tables[n] for n in NEW_TABLES], checkfirst=True)


def downgrade() -> None:
    for name in reversed(NEW_TABLES):
        op.drop_table(name)
