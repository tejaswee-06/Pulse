"""Regenerate the operation tables of docs/API_CONTRACTS.md from docs/openapi.json.

Usage (from the repository root):  python backend/scripts/generate_api_contracts.py
The hand-written Conventions and "Key response shapes" sections are preserved from the existing file.
"""
import json, re, sys
from collections import OrderedDict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCHEMA, DOC = ROOT / "docs" / "openapi.json", ROOT / "docs" / "API_CONTRACTS.md"
METHODS = ("get", "post", "put", "patch", "delete")
AUTH = {"admin": "X-Admin-Token", "core": "public", "demo": "demo (PULSE_DEMO_MODE=1)", "merchant-app": "merchant",
        "payments": "merchant", "voice": "merchant (session token or API key)", "growth": "merchant (per-feature gate)",
        "internal-paytm": "X-Pulse-Internal-Token", "merchant-copilot": "merchant (OWNER/STAFF for drafts)",
        "untagged": "public"}

def main() -> int:
    spec = json.loads(SCHEMA.read_text(encoding="utf-8"))
    groups: "OrderedDict[str, list]" = OrderedDict()
    total = 0
    for path, item in spec["paths"].items():
        for m in METHODS:
            op = item.get(m)
            if not op: continue
            total += 1
            tag = (op.get("tags") or ["untagged"])[0]
            groups.setdefault(tag, []).append((m.upper(), path, op.get("summary", "")))
    old = DOC.read_text(encoding="utf-8")
    head = old.split("\n## ", 1)[0]
    head = re.sub(r"\d+ operations", f"{total} operations", head)
    conv = "## " + old.split("\n## ", 1)[1].split("\n## ")[0] if "\n## Conventions" in old else ""
    bp = ""
    if "## Blueprint page APIs" in old:
        bp = "## Blueprint page APIs" + old.split("## Blueprint page APIs", 1)[1].split("\n## ")[0]
    shapes = "## Key response shapes" + old.split("## Key response shapes", 1)[1] if "## Key response shapes" in old else ""
    out = [head.rstrip(), "", conv.rstrip(), ""]
    for tag in sorted(groups):
        out += [f"## {tag} — auth: {AUTH.get(tag, 'see route')}", "", "| Method | Path | Summary |", "|---|---|---|"]
        out += [f"| {m} | `{p}` | {s} |" for m, p, s in sorted(groups[tag], key=lambda r: (r[1], r[0]))]
        out.append("")
    if bp: out += [bp.rstrip(), ""]
    out += [shapes.rstrip(), ""]
    DOC.write_text("\n".join(out), encoding="utf-8")
    print(f"wrote {DOC} with {total} operations in {len(groups)} groups")
    return 0

if __name__ == "__main__":
    sys.exit(main())
