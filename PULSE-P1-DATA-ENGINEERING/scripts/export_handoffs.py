"""Export CustomerFeaturePack, MerchantEvidencePack and DataQualityReport.

Usage: python scripts/export_handoffs.py [--seed N] [--start-date YYYY-MM-DD] [--customers N] [--scenarios A B C] [--data-dir DIR]
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from pulse_p1.pipeline.run_pipeline import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main(["export", *sys.argv[1:]]))
