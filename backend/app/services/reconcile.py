"""Reconciliation: re-query unresolved orders with Paytm's Transaction Status API on a bounded schedule.

Catches missed webhooks (endpoint down), delayed bank responses and abandoned checkouts. Run it from cron / a
worker (``python -m app.cli reconcile``) or enable the in-process loop with PULSE_RECONCILE_INTERVAL_SECONDS.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime

from sqlalchemy import select

from ..context import AppContext
from ..database import session_scope, utcnow
from ..models import PaymentOrder
from .payments import check_order_status, payload_for_stream

log = logging.getLogger("pulse.reconcile")
OPEN_STATUSES = ("INITIATED", "PENDING", "UNKNOWN")


@dataclass
class ReconcileReport:
    checked: int = 0
    updated: int = 0
    errors: int = 0
    notes: dict[str, int] = field(default_factory=dict)


def reconcile_unresolved(ctx: AppContext, now: datetime | None = None, limit: int = 200) -> ReconcileReport:
    now = now or utcnow()
    report = ReconcileReport()
    with session_scope(ctx.session_factory) as db:
        order_ids = list(db.scalars(
            select(PaymentOrder.order_id)
            .where(PaymentOrder.status.in_(OPEN_STATUSES), PaymentOrder.next_status_check_at.is_not(None),
                   PaymentOrder.next_status_check_at <= now)
            .order_by(PaymentOrder.next_status_check_at).limit(limit)))
    for oid in order_ids:
        publish: tuple[str, dict] | None = None
        with session_scope(ctx.session_factory) as db:
            order = db.get(PaymentOrder, oid)
            if order is None:
                continue
            outcome = check_order_status(db, ctx.settings, ctx.client_factory, order, "RECONCILE")
            report.checked += 1
            if outcome is None:
                report.errors += 1
                continue
            report.notes[outcome.note.split(":")[0]] = report.notes.get(outcome.note.split(":")[0], 0) + 1
            if outcome.changed:
                report.updated += 1
                db.flush()
                publish = (order.merchant_id, payload_for_stream(db, outcome))
        if publish:   # only after the transaction committed, so a client that re-fetches sees the same data
            ctx.broker.publish(publish[0], "payment.updated", publish[1])
    return report
