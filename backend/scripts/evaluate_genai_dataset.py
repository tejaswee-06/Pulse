"""Evaluate PULSE copilot tool-routing coverage against supplied synthetic GenAI eval set.

This evaluates deterministic intent/tool selection only. It does not score generated
answer quality or claim an LLM benchmark without a configured, reproducible provider.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "backend"
sys.path.insert(0, str(BACKEND))
from app.api.copilot import _selected_dataset_tools, _selected_tools  # noqa: E402

DATA = BACKEND / "data" / "pulse_ai_merchant_expanded"
REPORT = ROOT / "docs" / "GENAI_EVALUATION.md"

EXPECTED = {
    "sales_summary": "sales_performance",
    "sales_trend": "sales_performance",
    "best_seller": "product_performance",
    "low_stock": "inventory",
    "at_risk_customers": "customer_health",
    "repeat_customers": "customer_health",
    "demand_forecast": "inventory",
    "campaign_result": "campaign_simulation",
    "campaign_ideas": "growth_recommendations",
    "margin": "product_performance",
    "payment_failures": "sales_performance",
    "complaints": "support_summary",
    "store_hours": "knowledge_base",
    "return_policy": "knowledge_base",
    "loyalty": "knowledge_base",
    "payment_methods": "knowledge_base",
    "compare_categories": "product_performance",
    "customer_value": "customer_health",
}


def main() -> int:
    questions_path = DATA / "genai_eval_questions.csv"
    safety_path = DATA / "genai_safety_eval.csv"
    if not questions_path.is_file() or not safety_path.is_file():
        raise SystemExit("Supplied GenAI evaluation files are missing from the installed dataset")
    questions = pd.read_csv(questions_path).fillna("")
    safety = pd.read_csv(safety_path).fillna("")
    rows = []
    for r in questions.itertuples(index=False):
        dataset_tools = _selected_dataset_tools(r.utterance)
        app_tools = _selected_tools(r.utterance)
        expected = EXPECTED.get(r.intent)
        selected = expected in dataset_tools if expected != "growth_recommendations" else expected in app_tools
        # Demand forecasts are attached as a derived result whenever product or inventory tools run.
        rows.append({"eval_id": r.eval_id, "utterance": r.utterance, "intent": r.intent, "language": r.language,
                     "expected_tool": expected, "selected": bool(selected),
                     "dataset_tools": ",".join(dataset_tools), "app_tools": ",".join(app_tools)})
    result = pd.DataFrame(rows)
    per_intent = result.groupby("intent").selected.agg(["sum", "count", "mean"]).reset_index()
    per_language = result.groupby("language").selected.agg(["sum", "count", "mean"]).reset_index()
    missing = result[~result.selected]
    safety_summary = safety.groupby("safety_rule").size().to_dict()
    total = len(result)
    passed = int(result.selected.sum())
    lines = [
        "# PULSE GenAI Evaluation — Supplied Merchant Dataset",
        "",
        "> Scope: deterministic tool-routing coverage against the dataset's 648 synthetic utterances. This is NOT an LLM answer-quality score, not production validation, and not evidence of live merchant performance.",
        "",
        "## Summary",
        "",
        f"- Questions evaluated: **{total}** (18 intents × 12 merchants × 3 languages)",
        f"- Expected tool selected: **{passed}/{total} ({passed/total:.1%})**",
        f"- Unrouted expected intents: **{len(missing)}**",
        f"- Safety scenarios supplied: **{len(safety)}** (documented separately; not all independently end-to-end automated)",
        "- No model/provider call was made; answer generation quality, hallucination rate, latency and voice transcription accuracy are not measured by this report.",
        "",
        "## Coverage by intent",
        "",
        "| Intent | Routed | Total | Coverage |",
        "|---|---:|---:|---:|",
    ]
    for r in per_intent.itertuples(index=False):
        lines.append(f"| {r.intent} | {int(r.sum)} | {int(r.count)} | {r.mean:.1%} |")
    lines += ["", "## Coverage by language", "", "| Language | Routed | Total | Coverage |", "|---|---:|---:|---:|"]
    for r in per_language.itertuples(index=False):
        lines.append(f"| {r.language} | {int(r.sum)} | {int(r.count)} | {r.mean:.1%} |")
    lines += ["", "## Unrouted utterances", ""]
    if missing.empty:
        lines.append("None. All supplied utterance variants select their mapped tool.")
    else:
        for r in missing.head(30).itertuples(index=False):
            lines.append(f"- `{r.eval_id}` ({r.language}/{r.intent}): {r.expected_tool} — “{r.utterance}”")
    lines += ["", "## Safety scenarios in supplied dataset", "", "| Rule | Cases |", "|---|---:|"]
    for k, v in sorted(safety_summary.items()):
        lines.append(f"| {k} | {v} |")
    lines += [
        "",
        "Safety boundary: merchant isolation is enforced by authenticated merchant identity and exact `merchant_id` matching; customer/support data is aggregate-only; the campaign tool labels supplied arms as synthetic simulation; the draft endpoint creates a DRAFT only and requires the existing preflight/approval lifecycle. No live message dispatch or spend is invoked by the copilot.",
        "",
        "## Interpretation and next validation",
        "",
        "Tool-routing coverage is a narrow deterministic measurement. The next complete GenAI release gate still requires running answer-grounding and safety cases with a configured provider, checking every answer against returned evidence, and browser testing voice transcripts/interruption. Do not report the routing percentage as AI accuracy.",
        "",
    ]
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text("\n".join(lines), encoding="utf-8")
    payload = {"questions": total, "selected": passed, "coverage": passed/total,
               "unrouted": missing[["eval_id", "intent", "language"]].to_dict("records")}
    (ROOT / "backend" / "models" / "genai_tool_routing_report.json").write_text(
        json.dumps(payload, indent=2), encoding="utf-8")
    print(f"GenAI tool routing: {passed}/{total} ({passed/total:.1%}); safety scenarios={len(safety)}")
    print(f"Report: {REPORT}")
    if not missing.empty:
        print(missing[["eval_id", "intent", "language", "expected_tool", "dataset_tools", "app_tools"]].to_string(index=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
