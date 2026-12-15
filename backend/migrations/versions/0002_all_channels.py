"""Authorised multi-channel payments, merchant sales and product-level ledger.

Revision ID: 0002_all_channels
Revises: 0001
"""
from alembic import op
import sqlalchemy as sa

revision = "0002_all_channels"
down_revision = "0001"
branch_labels = None
depends_on = None

NEW_TABLES = (
    "provider_connection", "product", "statement_import_batch", "sales_order",
    "sales_order_item", "provider_event", "reconciliation_issue",
    "inventory_snapshot", "order_payment_allocation",
)


def upgrade() -> None:
    # New entities are created from the application's SQLAlchemy metadata so constraints,
    # composite merchant scoping and indexes stay aligned with the canonical models.
    from app.database import Base
    from app import models  # noqa: F401
    bind = op.get_bind()
    selected = [Base.metadata.tables[name] for name in NEW_TABLES]
    Base.metadata.create_all(bind=bind, tables=selected, checkfirst=True)

    with op.batch_alter_table("payment_order") as batch:
        batch.add_column(sa.Column("sales_order_id", sa.String(60), nullable=True))
        batch.add_column(sa.Column("qr_code_id", sa.String(80), nullable=True))
        batch.add_column(sa.Column("qr_data", sa.String(3000), nullable=True))
        batch.create_foreign_key("fk_payment_order_sales_order", "sales_order", ["sales_order_id"], ["sales_order_id"])
        batch.create_index("ix_payment_order_sales_order_id", ["sales_order_id"], unique=False)

    with op.batch_alter_table("payment_transaction") as batch:
        batch.add_column(sa.Column("connection_id", sa.Integer(), nullable=True))
        batch.add_column(sa.Column("source_channel", sa.String(32), nullable=False,
                                   server_default="PAYTM_PG_CHECKOUT"))
        batch.add_column(sa.Column("verification_level", sa.String(24), nullable=False,
                                   server_default="PROVIDER_VERIFIED"))
        batch.add_column(sa.Column("data_freshness", sa.String(20), nullable=False,
                                   server_default="REAL_TIME"))
        batch.add_column(sa.Column("external_order_ref", sa.String(100), nullable=True))
        batch.add_column(sa.Column("terminal_id", sa.String(64), nullable=True))
        batch.add_column(sa.Column("outlet_id", sa.String(64), nullable=True))
        batch.drop_constraint("uq_payment_provider_txn", type_="unique")
        batch.create_unique_constraint("uq_payment_merchant_provider_txn",
                                        ["merchant_id", "provider", "provider_txn_id"])
        batch.create_foreign_key("fk_payment_transaction_provider_connection", "provider_connection", ["connection_id"], ["id"])
        batch.create_index("ix_payment_transaction_connection_id", ["connection_id"], unique=False)
        batch.create_index("ix_payment_transaction_external_order_ref", ["external_order_ref"], unique=False)


def downgrade() -> None:
    with op.batch_alter_table("payment_transaction") as batch:
        batch.drop_index("ix_payment_transaction_external_order_ref")
        batch.drop_index("ix_payment_transaction_connection_id")
        batch.drop_constraint("uq_payment_merchant_provider_txn", type_="unique")
        batch.create_unique_constraint("uq_payment_provider_txn", ["provider", "provider_txn_id"])
        batch.drop_column("outlet_id")
        batch.drop_column("terminal_id")
        batch.drop_column("external_order_ref")
        batch.drop_column("data_freshness")
        batch.drop_column("verification_level")
        batch.drop_column("source_channel")
        batch.drop_column("connection_id")

    with op.batch_alter_table("payment_order") as batch:
        batch.drop_index("ix_payment_order_sales_order_id")
        batch.drop_constraint("fk_payment_order_sales_order", type_="foreignkey")
        batch.drop_column("qr_data")
        batch.drop_column("qr_code_id")
        batch.drop_column("sales_order_id")

    from app.database import Base
    from app import models  # noqa: F401
    bind = op.get_bind()
    for name in reversed(NEW_TABLES):
        Base.metadata.tables[name].drop(bind=bind, checkfirst=True)
