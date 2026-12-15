"""PULSE P1 schemas and the data dictionary builder."""
from __future__ import annotations

import json
from pathlib import Path

from .base import SCHEMA_VERSION, EntitySpec, FieldSpec
from .customer import CUSTOMER_ENTITY, ConsentStatus, Customer, CustomerStatus, OptOutStatus
from .event import EVENT_ENTITY, EVENT_FAMILIES, ConsentEvent, ConsentEventType
from .feature import FEATURE_SPECS, FEATURE_VERSION, CustomerFeatureRecord, FeatureSpec
from .merchant import MERCHANT_ENTITY, Merchant
from .transaction import (
    STATUS_NORMALISATION,
    TRANSACTION_ENTITY,
    VALID_STATUS_COMBINATIONS,
    PaymentStatus,
    Transaction,
    TransactionStatus,
    TransactionType,
)

RAW_ENTITIES: list[EntitySpec] = [MERCHANT_ENTITY, CUSTOMER_ENTITY, TRANSACTION_ENTITY, EVENT_ENTITY]

__all__ = [
    "SCHEMA_VERSION", "EntitySpec", "FieldSpec", "RAW_ENTITIES", "FEATURE_SPECS", "FEATURE_VERSION",
    "Merchant", "Customer", "Transaction", "ConsentEvent", "CustomerFeatureRecord", "FeatureSpec",
    "ConsentStatus", "OptOutStatus", "CustomerStatus", "ConsentEventType", "TransactionType",
    "TransactionStatus", "PaymentStatus", "STATUS_NORMALISATION", "VALID_STATUS_COMBINATIONS",
    "EVENT_FAMILIES", "build_data_dictionary", "write_data_dictionary",
]


def build_data_dictionary() -> dict:
    return {
        "schema_version": SCHEMA_VERSION,
        "feature_version": FEATURE_VERSION,
        "entities": [
            {"entity": e.name, "description": e.description, "storage": e.storage,
             "fields": [f.to_dict() for f in e.fields]}
            for e in RAW_ENTITIES
        ],
        "event_families": EVENT_FAMILIES,
        "customer_features": [f.to_dict() for f in FEATURE_SPECS],
    }


def _md_cell(v) -> str:
    if v is None:
        return "—"
    if isinstance(v, list):
        return ", ".join(str(x) for x in v)
    return str(v).replace("|", "\\|")


def write_data_dictionary(json_path: Path, md_path: Path) -> None:
    dd = build_data_dictionary()
    json_path.parent.mkdir(parents=True, exist_ok=True)
    json_path.write_text(json.dumps(dd, indent=2), encoding="utf-8")

    lines = ["# PULSE P1 — Data Dictionary", "",
             f"Schema version `{dd['schema_version']}` · feature version `{dd['feature_version']}`.", "",
             "Generated from `src/pulse_p1/schemas/` (single source of truth). "
             "Machine-readable copy: `docs/data_dictionary.json`.", "",
             "All records are synthetic (`is_synthetic = true`). Customer keys are pseudonymous; "
             "no names, phone numbers, emails or other direct identifiers exist anywhere in the dataset.", ""]
    for ent in dd["entities"]:
        lines += [f"## Entity: `{ent['entity']}`", "", ent["description"], "", f"Storage: `{ent['storage']}`", "",
                  "| Field | Type | Required | Nullable | Allowed values | Units | Constraints | Key | Privacy | Description |",
                  "|---|---|---|---|---|---|---|---|---|---|"]
        for f in ent["fields"]:
            lines.append("| " + " | ".join(_md_cell(x) for x in [
                f"`{f['name']}`", f["type"], "yes" if f["required"] else "no", "yes" if f["nullable"] else "no",
                f["allowed_values"], f["units"], f["constraints"], f["key"], f["privacy"], f["description"]]) + " |")
        lines.append("")
    lines += ["## Event families", "", "| Family | Representation |", "|---|---|"]
    lines += [f"| {k} | {v} |" for k, v in dd["event_families"].items()]
    lines += ["", "## Customer features (CustomerFeaturePack)", "",
              "Every feature is computed from validated transaction records only — never from scenario truth.", "",
              "| Feature | Type | Formula | Window | Units | Null handling | Source fields | Version |",
              "|---|---|---|---|---|---|---|---|"]
    for f in dd["customer_features"]:
        lines.append("| " + " | ".join(_md_cell(x) for x in [
            f"`{f['name']}`", f["type"], f["formula"], f["window"], f["units"], f["null_handling"],
            f["source_fields"], f["version"]]) + " |")
    lines += ["", "Identity / context columns also present in each feature row: `merchant_id`, `customer_id`, "
              "`analysis_date`, `consent_status`, `opt_out_status`, `customer_status`, `segment_name`, "
              "`customer_dq_flag`, `feature_version`, `calculation_timestamp`.", ""]
    md_path.write_text("\n".join(lines), encoding="utf-8")
