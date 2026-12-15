"""The operations CLI against a throwaway SQLite file (schema from Alembic, like production)."""
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session

from app.cli import main
from app.models import Customer, MerchantApiKey, PaymentTransaction

BACKEND = Path(__file__).resolve().parents[1]


def test_cli_migrate_seed_keys_reconcile(tmp_path, monkeypatch, capsys):
    url = f"sqlite:///{tmp_path / 'cli.db'}"
    monkeypatch.setenv("DATABASE_URL", url)
    monkeypatch.setenv("PAYTM_MID", "")                  # no Paytm connection in this test
    monkeypatch.setenv("PULSE_ADMIN_TOKEN", "x")
    assert main(["seed"]) == 2                           # refuses to run before the schema exists
    cfg = Config(str(BACKEND / "alembic.ini")); cfg.set_main_option("script_location", str(BACKEND / "migrations"))
    command.upgrade(cfg, "head")
    assert main(["seed"]) == 0
    out = capsys.readouterr().out
    assert "API key for MERCHANT_001: pk_" in out and "none (PAYTM_MID not set)" in out
    with Session(create_engine(url)) as db:
        assert db.scalar(select(func.count()).select_from(Customer)) == 4200
        assert db.scalar(select(func.count()).select_from(MerchantApiKey)) >= 3
        assert db.scalar(select(func.count()).select_from(PaymentTransaction)) == 15910
    assert main(["create-api-key", "MERCHANT_001"]) == 0 and main(["create-api-key", "NOPE"]) == 1
    assert main(["reconcile"]) == 0 and "checked=0" in capsys.readouterr().out
    assert main(["refresh-summaries"]) == 0
