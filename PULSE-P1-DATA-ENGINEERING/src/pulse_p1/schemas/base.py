"""Field registry shared by every schema.

Each entity declares its fields once as ``FieldSpec`` records. The same records
drive the data dictionary (Markdown + JSON) so documentation cannot drift from
code.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

SCHEMA_VERSION = "p1.schema.1.0.0"

# Privacy classes
PSEUDONYMOUS_ID = "PSEUDONYMOUS_ID"      # synthetic key, no direct identity
INTERNAL = "INTERNAL"                    # business data, not personal
BEHAVIOURAL = "BEHAVIOURAL"              # customer-level behaviour derived from transactions
CONSENT = "CONSENT"                      # consent / opt-out state (compliance relevant)
SYSTEM = "SYSTEM_METADATA"


@dataclass(frozen=True)
class FieldSpec:
    name: str
    entity: str
    type: str
    description: str
    required: bool = True
    nullable: bool = False
    allowed_values: list[str] | None = None
    units: str | None = None
    constraints: str | None = None
    key: str | None = None               # "PK", "FK -> entity.field", "UNIQUE"
    privacy: str = INTERNAL

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class EntitySpec:
    name: str
    description: str
    storage: str
    fields: list[FieldSpec] = field(default_factory=list)

    @property
    def field_names(self) -> list[str]:
        return [f.name for f in self.fields]
