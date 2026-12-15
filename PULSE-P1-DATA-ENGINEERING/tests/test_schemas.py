import json
from datetime import datetime, timezone

import pandas as pd
import pytest
from pydantic import ValidationError

from pulse_p1.schemas import (CUSTOMER_ENTITY, EVENT_ENTITY, MERCHANT_ENTITY, RAW_ENTITIES, TRANSACTION_ENTITY,
                              Customer, Merchant, Transaction, build_data_dictionary, write_data_dictionary)

IST = datetime(2026, 6, 1, 10, tzinfo=timezone.utc).astimezone().tzinfo


def _txn(**kw):
    base = dict(transaction_id="TXN_10000001", merchant_id="MERCHANT_001", customer_id="CUSTOMER_100001",
                transaction_timestamp=datetime(2026, 6, 1, 10, tzinfo=timezone.utc), amount_paise=1000,
                transaction_status="SUCCESS", payment_status="SUCCESS", transaction_type="PURCHASE",
                payment_method="UPI", source_event_id="SRCEVT_1")
    base.update(kw)
    return base


def test_valid_transaction():
    Transaction.model_validate(_txn())


@pytest.mark.parametrize("change", [
    {"transaction_id": "TX1"},
    {"amount_paise": 0},
    {"amount_paise": -5},
    {"transaction_timestamp": datetime(2026, 6, 1, 10)},          # naive
    {"payment_status": "FAILED"},                                  # inconsistent combination
    {"transaction_type": "REFUND", "transaction_status": "REFUNDED"},  # refund without reference
    {"transaction_status": "PENDING"},
])
def test_invalid_transaction(change):
    with pytest.raises(ValidationError):
        Transaction.model_validate(_txn(**change))


def test_customer_and_merchant_models():
    Customer.model_validate(dict(customer_id="CUSTOMER_000001", merchant_id="MERCHANT_001",
                                 customer_created_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
                                 consent_status="UNKNOWN", opt_out_status="OPTED_OUT", customer_status="ACTIVE",
                                 acquisition_channel="QR_PAYMENT"))
    with pytest.raises(ValidationError):
        Customer.model_validate(dict(customer_id="CUST1", merchant_id="M", customer_created_at=datetime.now(timezone.utc),
                                     consent_status="MAYBE", opt_out_status="X", customer_status="ACTIVE",
                                     acquisition_channel="QR_PAYMENT"))
    with pytest.raises(ValidationError):
        Merchant.model_validate(dict(merchant_id="MERCHANT_001", merchant_name_or_alias="x", merchant_category="x",
                                     scenario_id="A", created_at=datetime(2026, 1, 1)))


def test_dictionary_complete(tmp_path):
    dd = build_data_dictionary()
    for ent in dd["entities"]:
        for f in ent["fields"]:
            for key in ("name", "entity", "type", "description", "required", "nullable", "privacy"):
                assert key in f and f[key] is not None, (ent["entity"], f)
    for f in dd["customer_features"]:
        assert all(f[k] for k in ("formula", "window", "units", "null_handling", "source_fields", "version"))
    j, m = tmp_path / "dd.json", tmp_path / "dd.md"
    write_data_dictionary(j, m)
    assert json.loads(j.read_text())["schema_version"]
    assert "customer_id" in m.read_text()


def test_raw_files_match_entity_specs(pipeline):
    for ent, name in ((MERCHANT_ENTITY, "merchants"), (CUSTOMER_ENTITY, "customers"),
                      (TRANSACTION_ENTITY, "transactions"), (EVENT_ENTITY, "consent_events")):
        cols = list(pd.read_csv(pipeline.raw_dir / f"{name}.csv", nrows=1).columns)
        assert cols == ent.field_names, name
    assert len(RAW_ENTITIES) == 4


def test_clean_transactions_pass_schema(pipeline):
    t = pd.read_parquet(pipeline.processed_dir / "transactions_clean.parquet")
    for row in t.sample(500, random_state=1)[list(Transaction.model_fields)].to_dict("records"):
        Transaction.model_validate({k: (None if isinstance(v, float) and pd.isna(v) else v) for k, v in row.items()})
