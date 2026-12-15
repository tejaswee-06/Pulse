"""Backend configuration. Everything comes from environment variables (optionally a local .env).

Secrets (the Paytm Merchant Key) are only ever read server-side and are never serialised
into API responses, logs or the database (the DB stores a *reference* such as ``env:PAYTM_MERCHANT_KEY``).
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
PROJECT_ROOT = BACKEND_DIR.parent

PAYTM_HOSTS = {
    "staging": "https://securestage.paytmpayments.com",
    "production": "https://secure.paytmpayments.com",
}


def _load_dotenv(path: Path) -> None:
    """Tiny .env reader (no extra dependency). Real environment variables win."""
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def _int(name: str, default: int) -> int:
    raw = os.environ.get(name, "")
    return int(raw) if raw.strip() else default


@dataclass
class Settings:
    paytm_env: str = "staging"
    paytm_mid: str = ""
    paytm_merchant_key: str = field(default="", repr=False)   # never printed
    paytm_website_name: str = "WEBSTAGING"
    paytm_client_id: str = ""
    paytm_dqr_base_url: str = ""
    paytm_pos_base_url: str = ""
    paytm_callback_url: str = ""
    paytm_payment_webhook_url: str = ""
    paytm_refund_webhook_url: str = ""
    # Pulse merchant that owns the single staging MID configured via env (hackathon proof set-up).
    paytm_pulse_merchant_id: str = "MERCHANT_001"
    database_url: str = "sqlite:///./pulse_dev.db"
    frontend_url: str = "http://localhost:3000"
    p1_project_dir: Path = PROJECT_ROOT / "PULSE-P1-DATA-ENGINEERING"
    admin_token: str = field(default="", repr=False)
    min_order_paise: int = 100            # Rs 1
    max_order_paise: int = 20_000_000     # Rs 2,00,000 (configurable)
    http_timeout_seconds: int = 20
    reconcile_interval_seconds: int = 0   # 0 = no in-process loop (use `python -m app.cli reconcile` via cron)
    sse_heartbeat_seconds: int = 15
    # Demo endpoints (synthetic merchants, simulated providers). Never enable on a production deployment
    # that serves real merchants unless the demo is isolated in its own database.
    demo_enabled: bool = False
    cors_origins: tuple[str, ...] = ()
    # --- GenAI (server-side only; keys never leave the backend) -----------------------------------------
    # Gemini is the primary copilot provider. The grounded deterministic answer works without any key.
    gemini_api_key: str = field(default="", repr=False)
    gemini_model: str = "gemini-2.5-flash"
    gemini_base_url: str = "https://generativelanguage.googleapis.com/v1beta"
    gemini_timeout_seconds: int = 15
    # Optional OpenAI-compatible provider kept from Checkpoint 04 (used only if Gemini is not configured).
    copilot_api_key: str = field(default="", repr=False)
    copilot_base_url: str = "https://api.openai.com/v1"
    copilot_model: str = "gpt-4o-mini"
    copilot_timeout_seconds: int = 12
    # --- Voice (ElevenLabs text-to-speech / speech-to-text, proxied by the backend) ---------------------
    elevenlabs_api_key: str = field(default="", repr=False)
    elevenlabs_base_url: str = "https://api.elevenlabs.io"
    elevenlabs_voice_id_en: str = ""
    elevenlabs_voice_id_hi: str = ""
    elevenlabs_tts_model: str = "eleven_multilingual_v2"
    elevenlabs_stt_model: str = "scribe_v1"
    elevenlabs_timeout_seconds: int = 20
    voice_max_chars: int = 900
    # --- Internal Paytm views (geographic expansion, field sales). Separate from merchant screens. ---------
    internal_token: str = field(default="", repr=False)
    # Interactive API docs (/docs, /redoc, /openapi.json). V6 D.10: restrict them outside development.
    api_docs: bool = True

    @property
    def paytm_host(self) -> str:
        return PAYTM_HOSTS[self.paytm_env]

    @property
    def is_test_environment(self) -> bool:
        return self.paytm_env != "production"

    @property
    def environment_label(self) -> str:
        return "LIVE" if self.paytm_env == "production" else "TEST"

    def validate(self) -> None:
        if self.paytm_env not in PAYTM_HOSTS:
            raise ValueError(f"PAYTM_ENV must be one of {sorted(PAYTM_HOSTS)}, got {self.paytm_env!r}")


def load_settings(env_file: Path | None = None) -> Settings:
    _load_dotenv(env_file or (BACKEND_DIR / ".env"))
    e = os.environ
    s = Settings(
        paytm_env=e.get("PAYTM_ENV", "staging").strip().lower() or "staging",
        paytm_mid=e.get("PAYTM_MID", "").strip(),
        paytm_merchant_key=e.get("PAYTM_MERCHANT_KEY", "").strip(),
        paytm_website_name=e.get("PAYTM_WEBSITE_NAME", "WEBSTAGING").strip() or "WEBSTAGING",
        paytm_client_id=e.get("PAYTM_CLIENT_ID", "").strip(),
        paytm_dqr_base_url=e.get("PAYTM_DQR_BASE_URL", "").strip().rstrip("/"),
        paytm_pos_base_url=e.get("PAYTM_POS_BASE_URL", "").strip().rstrip("/"),
        paytm_callback_url=e.get("PAYTM_CALLBACK_URL", "").strip(),
        paytm_payment_webhook_url=e.get("PAYTM_PAYMENT_WEBHOOK_URL", "").strip(),
        paytm_refund_webhook_url=e.get("PAYTM_REFUND_WEBHOOK_URL", "").strip(),
        paytm_pulse_merchant_id=e.get("PAYTM_PULSE_MERCHANT_ID", "MERCHANT_001").strip(),
        database_url=e.get("DATABASE_URL", "").strip() or "sqlite:///./pulse_dev.db",
        frontend_url=e.get("FRONTEND_URL", "").strip() or "http://localhost:3000",
        p1_project_dir=Path(e.get("PULSE_P1_DIR") or (PROJECT_ROOT / "PULSE-P1-DATA-ENGINEERING")),
        admin_token=e.get("PULSE_ADMIN_TOKEN", "").strip(),
        min_order_paise=_int("PULSE_MIN_ORDER_PAISE", 100),
        max_order_paise=_int("PULSE_MAX_ORDER_PAISE", 20_000_000),
        reconcile_interval_seconds=_int("PULSE_RECONCILE_INTERVAL_SECONDS", 0),
        demo_enabled=e.get("PULSE_DEMO_MODE", "").strip().lower() in ("1", "true", "yes"),
        cors_origins=tuple(o.strip() for o in e.get("PULSE_CORS_ORIGINS", "").split(",") if o.strip()),
        gemini_api_key=(e.get("GEMINI_API_KEY", "") or e.get("GOOGLE_API_KEY", "")).strip(),
        gemini_model=e.get("PULSE_GEMINI_MODEL", "").strip() or e.get("GEMINI_MODEL", "").strip() or "gemini-2.5-flash",
        gemini_base_url=(e.get("PULSE_GEMINI_BASE_URL", "").strip()
                         or "https://generativelanguage.googleapis.com/v1beta").rstrip("/"),
        gemini_timeout_seconds=_int("PULSE_GEMINI_TIMEOUT_SECONDS", 15),
        copilot_api_key=e.get("PULSE_COPILOT_API_KEY", "").strip(),
        copilot_base_url=e.get("PULSE_COPILOT_BASE_URL", "https://api.openai.com/v1").strip().rstrip("/"),
        copilot_model=e.get("PULSE_COPILOT_MODEL", "gpt-4o-mini").strip() or "gpt-4o-mini",
        copilot_timeout_seconds=_int("PULSE_COPILOT_TIMEOUT_SECONDS", 12),
        elevenlabs_api_key=(e.get("ELEVENLABS_API_KEY", "") or e.get("XI_API_KEY", "")).strip(),
        elevenlabs_base_url=(e.get("ELEVENLABS_BASE_URL", "").strip() or "https://api.elevenlabs.io").rstrip("/"),
        elevenlabs_voice_id_en=(e.get("ELEVENLABS_VOICE_ID_EN", "") or e.get("ELEVENLABS_VOICE_ID", "")).strip(),
        elevenlabs_voice_id_hi=(e.get("ELEVENLABS_VOICE_ID_HI", "") or e.get("ELEVENLABS_VOICE_ID", "")).strip(),
        elevenlabs_tts_model=e.get("ELEVENLABS_MODEL_ID", "").strip() or "eleven_multilingual_v2",
        elevenlabs_stt_model=e.get("ELEVENLABS_STT_MODEL_ID", "").strip() or "scribe_v1",
        elevenlabs_timeout_seconds=_int("ELEVENLABS_TIMEOUT_SECONDS", 20),
        voice_max_chars=_int("PULSE_VOICE_MAX_CHARS", 900),
        internal_token=e.get("PULSE_INTERNAL_TOKEN", "").strip(),
        api_docs=_api_docs_enabled(e),
    )
    s.validate()
    return s


def _api_docs_enabled(e) -> bool:
    """PULSE_API_DOCS=1/0 decides. Unset: on for local development (localhost frontend), off for deployments."""
    v = e.get("PULSE_API_DOCS", "").strip().lower()
    if v:
        return v in ("1", "true", "yes")
    fe = (e.get("FRONTEND_URL", "") or "http://localhost:3000").lower()
    return any(h in fe for h in ("://localhost", "://127.0.0.1", "://[::1]"))
