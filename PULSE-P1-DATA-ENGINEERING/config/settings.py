"""Thin re-export so `config/settings.py` exists alongside the YAML files.

The implementation lives in ``pulse_p1.settings`` (installed package). Use:

    from pulse_p1.settings import load_settings
"""
from pulse_p1.settings import CONFIG_DIR, PROJECT_ROOT, Settings, load_settings  # noqa: F401
