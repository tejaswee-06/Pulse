"""Run preprocessing + analytics stages (preprocess, features, segment, merchant-metrics, evidence).

Usage: python scripts/run_analytics.py [--data-dir DIR] [--analysis-date YYYY-MM-DD]
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from pulse_p1.pipeline.run_pipeline import main  # noqa: E402

if __name__ == "__main__":
    for stage in ("preprocess", "features", "segment", "merchant-metrics", "evidence"):
        rc = main([stage, *sys.argv[1:]])
        if rc:
            sys.exit(rc)
