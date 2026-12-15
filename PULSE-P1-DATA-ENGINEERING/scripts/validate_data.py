"""Validate raw data and write the data-quality report.

Usage: python scripts/validate_data.py [--seed N] [--start-date YYYY-MM-DD] [--customers N] [--scenarios A B C] [--data-dir DIR]
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from pulse_p1.pipeline.run_pipeline import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main(["validate", *sys.argv[1:]]))
