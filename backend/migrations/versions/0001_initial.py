"""initial schema: merchants, customers, Paytm connection, orders, payments, events, refunds, summaries, assignments

Revision ID: 0001
Revises:
"""
from alembic import op
import sqlalchemy as sa

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

DT = sa.DateTime(timezone=True)


def upgrade() -> None:
    op.create_table(
        "merchant",
        sa.Column("merchant_id", sa.String(40), primary_key=True),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("category", sa.String(80)),
        sa.Column("timezone", sa.String(60), nullable=False),
        sa.Column("scenario_id", sa.String(10)),
        sa.Column("is_synthetic", sa.Boolean, nullable=False),
        sa.Column("created_at", DT, nullable=False),
    )
    op.create_table(
        "merchant_api_key",
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
        sa.Column("merchant_id", sa.String(40), sa.ForeignKey("merchant.merchant_id"), nullable=False),
        sa.Column("key_hash", sa.String(64), nullable=False, unique=True),
        sa.Column("label", sa.String(100), nullable=False),
        sa.Column("active", sa.Boolean, nullable=False),
        sa.Column("created_at", DT, nullable=False),
    )
    op.create_index("ix_merchant_api_key_merchant_id", "merchant_api_key", ["merchant_id"])
    op.create_table(
        "customer",
        sa.Column("merchant_id", sa.String(40), sa.ForeignKey("merchant.merchant_id"), primary_key=True),
        sa.Column("customer_key", sa.String(64), primary_key=True),
        sa.Column("customer_created_at", DT),
        sa.Column("consent_status", sa.String(20), nullable=False),
        sa.Column("opt_out_status", sa.String(20), nullable=False),
        sa.Column("customer_status", sa.String(20), nullable=False),
        sa.Column("customer_dq_flag", sa.String(20)),
        sa.Column("acquisition_channel", sa.String(40)),
        sa.Column("is_synthetic", sa.Boolean, nullable=False),
    )
    op.create_table(
        "merchant_paytm_connection",
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
        sa.Column("merchant_id", sa.String(40), sa.ForeignKey("merchant.merchant_id"), nullable=False),
        sa.Column("provider", sa.String(20), nullable=False),
        sa.Column("mid", sa.String(64), nullable=False, unique=True),
        sa.Column("environment", sa.String(12), nullable=False),
        sa.Column("secret_reference", sa.String(200), nullable=False),
        sa.Column("website_name", sa.String(40), nullable=False),
        sa.Column("webhook_enabled", sa.Boolean, nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("created_at", DT, nullable=False),
    )
    op.create_index("ix_merchant_paytm_connection_merchant_id", "merchant_paytm_connection", ["merchant_id"])
    op.create_table(
        "payment_order",
        sa.Column("order_id", sa.String(50), primary_key=True),
        sa.Column("merchant_id", sa.String(40), sa.ForeignKey("merchant.merchant_id"), nullable=False),
        sa.Column("customer_key", sa.String(64)),
        sa.Column("campaign_id", sa.String(64)),
        sa.Column("experiment_id", sa.String(64)),
        sa.Column("assignment_arm", sa.String(20)),
        sa.Column("exposure_ref", sa.String(64)),
        sa.Column("amount_paise", sa.Integer, nullable=False),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("channel", sa.String(30), nullable=False),
        sa.Column("mid", sa.String(64), nullable=False),
        sa.Column("environment", sa.String(12), nullable=False),
        sa.Column("is_test", sa.Boolean, nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("token_expires_at", DT),
        sa.Column("status_check_count", sa.Integer, nullable=False),
        sa.Column("next_status_check_at", DT),
        sa.Column("anomaly", sa.String(60)),
        sa.Column("created_at", DT, nullable=False),
        sa.Column("updated_at", DT, nullable=False),
        sa.CheckConstraint("amount_paise > 0", name="ck_order_amount_positive"),
        sa.ForeignKeyConstraint(["merchant_id", "customer_key"], ["customer.merchant_id", "customer.customer_key"],
                                name="fk_order_customer"),
    )
    op.create_index("ix_payment_order_merchant_id", "payment_order", ["merchant_id"])
    op.create_index("ix_payment_order_campaign_id", "payment_order", ["campaign_id"])
    op.create_index("ix_payment_order_status", "payment_order", ["status"])
    op.create_index("ix_payment_order_next_status_check_at", "payment_order", ["next_status_check_at"])
    op.create_table(
        "payment_transaction",
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
        sa.Column("merchant_id", sa.String(40), sa.ForeignKey("merchant.merchant_id"), nullable=False),
        sa.Column("order_id", sa.String(50), sa.ForeignKey("payment_order.order_id"), unique=True),
        sa.Column("customer_key", sa.String(64)),
        sa.Column("source", sa.String(20), nullable=False),
        sa.Column("provider", sa.String(20), nullable=False),
        sa.Column("provider_txn_id", sa.String(80), nullable=False),
        sa.Column("bank_txn_id", sa.String(80)),
        sa.Column("mid", sa.String(64)),
        sa.Column("amount_paise", sa.Integer, nullable=False),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("payment_mode", sa.String(20)),
        sa.Column("provider_status", sa.String(30)),
        sa.Column("verified_status", sa.String(12), nullable=False),
        sa.Column("txn_at", DT),
        sa.Column("refunded_paise", sa.Integer, nullable=False),
        sa.Column("reversed_paise", sa.Integer, nullable=False),
        sa.Column("is_qualifying", sa.Boolean, nullable=False),
        sa.Column("is_test", sa.Boolean, nullable=False),
        sa.Column("is_synthetic", sa.Boolean, nullable=False),
        sa.Column("anomaly", sa.String(60)),
        sa.Column("created_at", DT, nullable=False),
        sa.Column("updated_at", DT, nullable=False),
        sa.UniqueConstraint("provider", "provider_txn_id", name="uq_payment_provider_txn"),
        sa.CheckConstraint("amount_paise > 0", name="ck_txn_amount_positive"),
    )
    op.create_index("ix_payment_transaction_merchant_id", "payment_transaction", ["merchant_id"])
    op.create_index("ix_payment_transaction_customer_key", "payment_transaction", ["customer_key"])
    op.create_index("ix_payment_transaction_txn_at", "payment_transaction", ["txn_at"])
    op.create_index("ix_payment_transaction_is_qualifying", "payment_transaction", ["is_qualifying"])
    op.create_index("ix_payment_merchant_customer_time", "payment_transaction",
                    ["merchant_id", "customer_key", "txn_at"])
    op.create_table(
        "payment_event",
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
        sa.Column("provider", sa.String(20), nullable=False),
        sa.Column("event_type", sa.String(20), nullable=False),
        sa.Column("merchant_id", sa.String(40)),
        sa.Column("mid", sa.String(64)),
        sa.Column("order_id", sa.String(50)),
        sa.Column("txn_id", sa.String(80)),
        sa.Column("received_at", DT, nullable=False),
        sa.Column("signature_valid", sa.Boolean, nullable=False),
        sa.Column("payload_hash", sa.String(64), nullable=False),
        sa.Column("processing_state", sa.String(30), nullable=False),
        sa.Column("delivery_count", sa.Integer, nullable=False),
        sa.Column("detail", sa.String(300)),
        sa.Column("payload", sa.JSON),
        sa.UniqueConstraint("event_type", "payload_hash", name="uq_event_payload"),
    )
    op.create_index("ix_payment_event_merchant_id", "payment_event", ["merchant_id"])
    op.create_index("ix_payment_event_order_id", "payment_event", ["order_id"])
    op.create_table(
        "refund_event",
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
        sa.Column("merchant_id", sa.String(40), sa.ForeignKey("merchant.merchant_id"), nullable=False),
        sa.Column("refund_id", sa.String(80), nullable=False),
        sa.Column("txn_id", sa.String(80)),
        sa.Column("order_id", sa.String(50), sa.ForeignKey("payment_order.order_id"), nullable=False),
        sa.Column("refund_amount_paise", sa.Integer, nullable=False),
        sa.Column("refund_status", sa.String(12), nullable=False),
        sa.Column("refund_at", DT),
        sa.Column("applied", sa.Boolean, nullable=False),
        sa.Column("anomaly", sa.String(60)),
        sa.Column("created_at", DT, nullable=False),
        sa.UniqueConstraint("merchant_id", "refund_id", name="uq_refund_merchant_refid"),
    )
    op.create_index("ix_refund_event_merchant_id", "refund_event", ["merchant_id"])
    op.create_index("ix_refund_event_order_id", "refund_event", ["order_id"])
    op.create_table(
        "status_check_attempt",
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
        sa.Column("order_id", sa.String(50), nullable=False),
        sa.Column("merchant_id", sa.String(40), nullable=False),
        sa.Column("attempted_at", DT, nullable=False),
        sa.Column("trigger", sa.String(20), nullable=False),
        sa.Column("result_status", sa.String(30)),
        sa.Column("signature_valid", sa.Boolean),
        sa.Column("outcome", sa.String(200)),
    )
    op.create_index("ix_status_check_attempt_order_id", "status_check_attempt", ["order_id"])
    op.create_table(
        "customer_payment_summary",
        sa.Column("merchant_id", sa.String(40), primary_key=True),
        sa.Column("customer_key", sa.String(64), primary_key=True),
        sa.Column("successful_payment_count", sa.Integer, nullable=False),
        sa.Column("live_payment_count", sa.Integer, nullable=False),
        sa.Column("first_paid_at", DT),
        sa.Column("last_paid_at", DT),
        sa.Column("gross_paid_paise", sa.Integer, nullable=False),
        sa.Column("refunded_paise", sa.Integer, nullable=False),
        sa.Column("net_paid_paise", sa.Integer, nullable=False),
        sa.Column("frequency_90d", sa.Integer, nullable=False),
        sa.Column("recency_days", sa.Integer),
        sa.Column("segment_key", sa.String(30), nullable=False),
        sa.Column("segment_id", sa.String(80)),
        sa.Column("lifecycle_label", sa.String(20), nullable=False),
        sa.Column("as_of_date", sa.String(10)),
        sa.Column("updated_at", DT, nullable=False),
        sa.ForeignKeyConstraint(["merchant_id", "customer_key"], ["customer.merchant_id", "customer.customer_key"],
                                name="fk_summary_customer"),
    )
    op.create_table(
        "campaign_assignment",
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
        sa.Column("merchant_id", sa.String(40), sa.ForeignKey("merchant.merchant_id"), nullable=False),
        sa.Column("campaign_id", sa.String(64), nullable=False),
        sa.Column("customer_key", sa.String(64), nullable=False),
        sa.Column("arm", sa.String(20), nullable=False),
        sa.Column("assigned_at", DT, nullable=False),
        sa.UniqueConstraint("merchant_id", "campaign_id", "customer_key", name="uq_assignment_once"),
        sa.ForeignKeyConstraint(["merchant_id", "customer_key"], ["customer.merchant_id", "customer.customer_key"],
                                name="fk_assignment_customer"),
        sa.CheckConstraint("arm IN ('TREATMENT','HOLDOUT')", name="ck_assignment_arm"),
    )
    op.create_index("ix_campaign_assignment_merchant_id", "campaign_assignment", ["merchant_id"])
    op.create_index("ix_campaign_assignment_campaign_id", "campaign_assignment", ["campaign_id"])


def downgrade() -> None:
    for t in ("campaign_assignment", "customer_payment_summary", "status_check_attempt", "refund_event",
              "payment_event", "payment_transaction", "payment_order", "merchant_paytm_connection", "customer",
              "merchant_api_key", "merchant"):
        op.drop_table(t)
