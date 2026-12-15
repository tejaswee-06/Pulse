"""Configuration loading for PULSE P1.

Configuration is read from YAML files in ``config/``. A small set of values can be
overridden by environment variables (see ``.env.example``) or CLI flags.
"""
from __future__ import annotations

import copy
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

PROJECT_ROOT = Path(__file__).resolve().parents[2]
CONFIG_DIR = PROJECT_ROOT / "config"


def _load_yaml(path: Path) -> dict[str, Any]:
    with open(path, "r", encoding="utf-8") as fh:
        return yaml.safe_load(fh) or {}


@dataclass
class Settings:
    generator: dict[str, Any]
    scenarios: dict[str, Any]
    analytics: dict[str, Any]
    data_dir: Path
    extra: dict[str, Any] = field(default_factory=dict)

    # convenience paths -------------------------------------------------
    @property
    def raw_dir(self) -> Path: return self.data_dir / "raw"
    @property
    def processed_dir(self) -> Path: return self.data_dir / "processed"
    @property
    def features_dir(self) -> Path: return self.data_dir / "features"
    @property
    def segments_dir(self) -> Path: return self.data_dir / "segments"
    @property
    def evidence_dir(self) -> Path: return self.data_dir / "evidence"
    @property
    def metadata_dir(self) -> Path: return self.data_dir / "metadata"
    @property
    def truth_dir(self) -> Path: return self.data_dir / "metadata" / "scenario_truth"
    @property
    def reports_dir(self) -> Path: return self.data_dir / "reports"
    @property
    def exports_dir(self) -> Path: return self.data_dir / "exports"

    def ensure_dirs(self) -> None:
        for p in (self.raw_dir, self.processed_dir, self.features_dir, self.segments_dir,
                  self.evidence_dir, self.metadata_dir, self.truth_dir, self.reports_dir,
                  self.exports_dir):
            p.mkdir(parents=True, exist_ok=True)


def load_settings(
    *,
    data_dir: str | Path | None = None,
    seed: int | None = None,
    start_date: str | None = None,
    customers: int | None = None,
    scenarios: list[str] | None = None,
    history_days: int | None = None,
    analysis_date: str | None = None,
    faults_enabled: bool | None = None,
    config_dir: str | Path | None = None,
) -> Settings:
    """Load YAML config and apply overrides (CLI > env > YAML)."""
    cdir = Path(config_dir) if config_dir else CONFIG_DIR
    gen = _load_yaml(cdir / "generator_config.yaml")
    scen = _load_yaml(cdir / "scenario_config.yaml")
    ana = _load_yaml(cdir / "analytics_config.yaml")
    gen, scen, ana = copy.deepcopy(gen), copy.deepcopy(scen), copy.deepcopy(ana)

    env = os.environ
    seed = seed if seed is not None else (int(env["PULSE_SEED"]) if env.get("PULSE_SEED") else None)
    start_date = start_date or env.get("PULSE_START_DATE")
    if customers is None and env.get("PULSE_CUSTOMERS_PER_MERCHANT"):
        customers = int(env["PULSE_CUSTOMERS_PER_MERCHANT"])
    data_dir = data_dir or env.get("PULSE_DATA_DIR") or (PROJECT_ROOT / "data")

    if seed is not None:
        gen["seed"] = int(seed)
    if start_date:
        gen["history_start_date"] = start_date
    if customers is not None:
        gen["customers_per_merchant"] = int(customers)
    if scenarios:
        gen["scenarios"] = [s.upper() for s in scenarios]
    if history_days is not None:
        gen["history_days"] = int(history_days)
    if analysis_date:
        ana["analysis_date"] = analysis_date
    if faults_enabled is not None:
        gen.setdefault("faults", {})["enabled"] = bool(faults_enabled)

    unknown = [s for s in gen["scenarios"] if s not in scen["merchants"]]
    if unknown:
        raise ValueError(f"Unknown scenario id(s): {unknown}; known: {list(scen['merchants'])}")

    return Settings(generator=gen, scenarios=scen, analytics=ana, data_dir=Path(data_dir))
