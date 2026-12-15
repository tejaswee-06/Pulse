from app.intelligence.copilot import deterministic_answer, llm_answer


def test_fallback_is_data_grounded_and_never_claims_causal_campaign_lift():
    facts = {
        "business_snapshot": {
            "data_mode": "DEMO",
            "sales": {"purchases": 12, "net_revenue_paise": 12345},
            "customers": {"buying_customers": 8, "repeat_buyers": 3},
            "alerts": [],
        },
        "recommendations": {"recommendations": [{"objective_label": "Win back lapsed customers",
                                                "target_cohort": "LAPSED"}]},
    }
    answer = deterministic_answer("What should I do next?", facts, "en")
    assert "12" in answer and "₹123.45" in answer
    assert "proposal" in answer.lower()
    assert "holdout" in answer.lower()


def test_hindi_and_hinglish_fallbacks_keep_language():
    facts = {"business_snapshot": {"data_mode": "DEMO", "sales": {}, "customers": {}, "alerts": []}}
    assert "Aapke" in deterministic_answer("sales", facts, "hi")
    assert "PULSE" in deterministic_answer("sales", facts, "hinglish")


def test_optional_provider_is_off_without_secret():
    class Settings:
        copilot_api_key = ""
    assert llm_answer(Settings(), "hi", [], {}, "en") is None


def test_chat_endpoint_is_merchant_scoped_and_falls_back_without_llm(env):
    a = env.client.post("/api/v1/copilot/chat", headers=env.h("MERCHANT_001"),
                        json={"message": "How are my sales doing?", "language": "en"})
    b = env.client.post("/api/v1/copilot/chat", headers=env.h("MERCHANT_002"),
                        json={"message": "How are my sales doing?", "language": "en"})
    assert a.status_code == 200, a.text
    assert b.status_code == 200, b.text
    assert a.json()["source"] == "PULSE_DATA_FALLBACK"
    assert a.json()["message"] and b.json()["message"]
    assert a.json()["evidence"]["business_snapshot"]["merchant_id"] == "MERCHANT_001"
    assert b.json()["evidence"]["business_snapshot"]["merchant_id"] == "MERCHANT_002"
    assert a.json()["evidence"]["business_snapshot"]["merchant_id"] != b.json()["evidence"]["business_snapshot"]["merchant_id"]


def test_llm_numeric_guard_rejects_unbacked_claim(monkeypatch):
    import app.intelligence.copilot as copilot
    class Resp:
        def raise_for_status(self): pass
        def json(self): return {"choices": [{"message": {"content": "Sales rose by 50% last week."}}]}
    monkeypatch.setattr(copilot.requests, "post", lambda *a, **k: Resp())
    class Settings:
        copilot_api_key = "secret-test"
        copilot_base_url = "https://provider.example/v1"
        copilot_model = "test-model"
        copilot_timeout_seconds = 1
    assert copilot.llm_answer(Settings(), "did sales improve?", [], {"sales": {"total": 12}}, "en") is None


def test_campaign_draft_endpoint_does_not_auto_execute(env):
    before = env.client.get("/api/v1/campaigns", headers=env.h("MERCHANT_001")).json()["items"]
    res = env.client.post("/api/v1/copilot/drafts", headers=env.h("MERCHANT_001"),
                          json={"objective": "WIN_BACK", "language": "en"})
    # Small fixture data is not sufficient for a recommendation; no campaign may be created.
    assert res.status_code == 422, res.text
    after = env.client.get("/api/v1/campaigns", headers=env.h("MERCHANT_001")).json()["items"]
    assert len(after) == len(before)


def test_campaign_draft_creation_uses_recommendation_and_stays_draft(env, monkeypatch):
    import app.api.copilot as route
    from app.database import utcnow
    from datetime import timedelta
    now = utcnow()
    fake = {"recommendations": [{
        "campaign_objective": "WIN_BACK", "objective_label": "Win back lapsed customers",
        "target_cohort": "LAPSED", "recommended_product_ids": [],
        "recommended_offer": {"offer_type": "NON_PRICE", "discount_percent": 0},
        "recommended_channel": "SIMULATED_MESSAGE", "recommended_duration_days": 7,
        "recommended_holdout_percent": 20, "budget_suggestion": {"suggested_budget_paise": 5000},
        "recommended_fixed_cost_paise": 1000, "recommended_cost_per_message_paise": 100,
        "recommended_min_detectable_effect_pp": 5, "audience": {"eligible": 200},
        "assumptions": ["Synthetic fixture"],
    }]}
    monkeypatch.setattr(route, "recommend", lambda *args, **kwargs: fake)
    res = env.client.post("/api/v1/copilot/drafts", headers=env.h("MERCHANT_001"),
                          json={"objective": "WIN_BACK", "name": "Copilot draft test"})
    assert res.status_code == 201, res.text
    out = res.json()
    assert out["status"] == "DRAFT"
    assert out["data_mode"] == "DEMO"
    stored = env.client.get(f"/api/v1/campaigns/{out['campaign_id']}", headers=env.h("MERCHANT_001"))
    assert stored.status_code == 200
    assert stored.json()["status"] == "DRAFT"


def test_copilot_selects_aggregate_customer_tool_and_no_customer_rows(env):
    res = env.client.post("/api/v1/copilot/chat", headers=env.h("MERCHANT_001"),
                          json={"message": "Which customers should I focus on?", "language": "hinglish"})
    assert res.status_code == 200, res.text
    data = res.json()
    assert "customer_intelligence" in data["tools_used"]
    assert "items" not in data["evidence"].get("customer_intelligence", {})
    assert data["message"]


def test_hindi_intent_routes_to_insight_and_recommendation_tools():
    from app.api.copilot import _selected_tools
    selected = _selected_tools("बिक्री क्यों गिर रही है और अब क्या करूँ?")
    assert "business_insights" in selected
    assert "growth_recommendations" in selected


def test_natural_campaign_question_can_offer_a_draft_not_execute():
    from app.api.copilot import _draft_suggestion
    recs = [{"campaign_objective": "WIN_BACK", "objective_label": "Win back lapsed customers",
             "target_cohort": "LAPSED"}]
    suggestion = _draft_suggestion("What campaign should I run to win back lapsed customers?", recs)
    assert suggestion["objective"] == "WIN_BACK"
    assert suggestion["status"] == "PROPOSAL_REQUIRES_MERCHANT_REVIEW"


def test_copilot_tool_failure_returns_fallback_and_error_label(env, monkeypatch):
    import app.api.copilot as route
    monkeypatch.setattr(route.assurance_api, "dashboard", lambda **kwargs: (_ for _ in ()).throw(RuntimeError("internal")))
    res = env.client.post("/api/v1/copilot/chat", headers=env.h("MERCHANT_001"),
                          json={"message": "How are sales doing?", "language": "en"})
    assert res.status_code == 200, res.text
    assert "business_snapshot unavailable" in res.json()["tool_errors"]
    assert res.json()["message"]


def test_chat_returns_campaign_draft_suggestion_from_existing_recommendation(env, monkeypatch):
    import app.api.copilot as route
    rec = {"campaign_objective": "WIN_BACK", "objective_label": "Win back lapsed customers",
           "target_cohort": "LAPSED"}
    monkeypatch.setattr(route.assurance_api, "recommendations", lambda **kwargs: {"recommendations": [rec]})
    res = env.client.post("/api/v1/copilot/chat", headers=env.h("MERCHANT_001"),
                          json={"message": "What campaign should I run to win back lapsed customers?", "language": "en"})
    assert res.status_code == 200, res.text
    assert res.json()["draft_suggestion"]["objective"] == "WIN_BACK"
    assert res.json()["draft_suggestion"]["status"] == "PROPOSAL_REQUIRES_MERCHANT_REVIEW"


def test_expanded_synthetic_dataset_is_merchant_scoped_and_aggregate_only(env):
    res = env.client.post("/api/v1/copilot/chat", headers=env.h("MERCHANT_001"),
                          json={"message": "Which products are selling best and how is inventory?", "language": "en"})
    assert res.status_code == 200, res.text
    data = res.json()
    evidence = data["evidence"].get("dataset_evidence")
    assert evidence and evidence["synthetic"] is True
    assert evidence["merchant_scope"] == "MERCHANT_001"
    assert evidence["product_performance"]["products_with_sales"] > 0
    assert "low_stock_count" in evidence["inventory"]
    assert evidence["demand_forecast"]["available"] is True
    assert evidence["demand_forecast"]["horizon_days"] == 7
    serial = str(evidence)
    assert "customer_id" not in serial and "ticket_id" not in serial and "message" not in serial
    assert "synthetic demo dataset" in data["message"].lower()


def test_expanded_synthetic_dataset_does_not_cross_merchant_scope(env):
    from pathlib import Path
    from app.intelligence.dataset_tools import build_dataset_evidence
    root = Path(__file__).resolve().parents[1].parent
    a = build_dataset_evidence(root, "MERCHANT_001", ["sales_performance"])
    b = build_dataset_evidence(root, "MERCHANT_002", ["sales_performance"])
    assert a["merchant_scope"] == "MERCHANT_001"
    assert b["merchant_scope"] == "MERCHANT_002"
    assert a["sales_performance"]["current_28d_revenue_paise"] != b["sales_performance"]["current_28d_revenue_paise"]
    unknown = build_dataset_evidence(root, "MERCHANT_NOT_IN_DATASET", ["sales_performance"])
    assert unknown["available"] is False and unknown["merchant_found"] is False


def test_expanded_dataset_tool_selector_is_intent_based():
    from app.api.copilot import _selected_dataset_tools
    assert "product_performance" in _selected_dataset_tools("Which SKU is my best seller?")
    assert "inventory" in _selected_dataset_tools("Which items are low stock and need reorder?")
    assert "support_summary" in _selected_dataset_tools("Summarise unresolved complaints")
    assert "campaign_simulation" in _selected_dataset_tools("Did my campaign work? show ROI")



def test_synthetic_dataset_never_attached_to_real_merchant(env):
    from app.models import Merchant
    db = env.db()
    try:
        merchant = db.get(Merchant, "MERCHANT_002")
        merchant.is_synthetic = False
        db.commit()
    finally:
        db.close()
    res = env.client.post("/api/v1/copilot/chat", headers=env.h("MERCHANT_002"),
                          json={"message": "Which products are selling best?", "language": "en"})
    assert res.status_code == 200, res.text
    assert "dataset_evidence" not in res.json()["evidence"]


def test_llm_copilot_response_gets_server_enforced_synthetic_label(env, monkeypatch):
    import app.api.copilot as route
    monkeypatch.setattr(route, "llm_answer", lambda *args, **kwargs: "The top products are performing well.")
    res = env.client.post("/api/v1/copilot/chat", headers=env.h("MERCHANT_001"),
                          json={"message": "Which products are selling best?", "language": "en"})
    assert res.status_code == 200, res.text
    out = res.json()
    assert out["source"] == "LLM_GROUNDED"
    assert out["message"].startswith("Note: these are synthetic demo data, not live merchant records.")


def test_all_supplied_multilingual_genai_eval_utterances_route_to_expected_tools():
    import pandas as pd
    from pathlib import Path
    from app.api.copilot import _selected_dataset_tools, _selected_tools
    root = Path(__file__).resolve().parents[1]
    rows = pd.read_csv(root / "data" / "pulse_ai_merchant_expanded" / "genai_eval_questions.csv").fillna("")
    expected = {
        "sales_summary": "sales_performance", "sales_trend": "sales_performance",
        "best_seller": "product_performance", "low_stock": "inventory",
        "at_risk_customers": "customer_health", "repeat_customers": "customer_health",
        "demand_forecast": "inventory", "campaign_result": "campaign_simulation",
        "campaign_ideas": "growth_recommendations", "margin": "product_performance",
        "payment_failures": "sales_performance", "complaints": "support_summary",
        "store_hours": "knowledge_base", "return_policy": "knowledge_base",
        "loyalty": "knowledge_base", "payment_methods": "knowledge_base",
        "compare_categories": "product_performance", "customer_value": "customer_health",
    }
    misses = []
    for r in rows.itertuples(index=False):
        if expected[r.intent] == "growth_recommendations":
            ok = expected[r.intent] in _selected_tools(r.utterance)
        else:
            ok = expected[r.intent] in _selected_dataset_tools(r.utterance)
        if not ok:
            misses.append((r.eval_id, r.language, r.intent, r.utterance))
    assert len(rows) == 648
    assert misses == []


def test_expanded_dataset_returns_daily_sales_category_customer_and_language_matched_kb():
    from pathlib import Path
    from app.intelligence.dataset_tools import build_dataset_evidence
    root = Path(__file__).resolve().parents[1].parent
    data = build_dataset_evidence(root, "MERCHANT_001",
        ["sales_performance", "customer_health", "product_performance", "support_summary", "merchant_profile", "knowledge_base"],
        language="hinglish")
    assert data["sales_performance"]["latest_available_day"]["date"] == "2026-11-29"
    assert len(data["sales_performance"]["last_7_days"]) == 7
    assert "fastest_growing_category" in data["product_performance"]
    assert data["customer_health"]["repeat_customers_90d"] > 0
    assert "high_value_customers_top_quartile_count" in data["customer_health"]
    assert data["knowledge_base"]["documents"]
    assert all(d["language"] == "hinglish" for d in data["knowledge_base"]["documents"])
    serialized = str(data)
    assert "customer_id" not in serialized and "ticket_id" not in serialized


def test_exact_date_sales_uses_requested_day_and_never_substitutes_another_day():
    from pathlib import Path
    from app.intelligence.dataset_tools import build_dataset_evidence
    from app.intelligence.copilot import deterministic_answer
    root = Path(__file__).resolve().parents[1].parent
    yesterday = build_dataset_evidence(root, "MERCHANT_001", ["sales_performance"], requested_sales_date="YESTERDAY")
    assert yesterday["sales_performance"]["requested_day"]["available"] is True
    assert yesterday["sales_performance"]["requested_day"]["date"] == "2026-11-28"
    missing = build_dataset_evidence(root, "MERCHANT_001", ["sales_performance"], requested_sales_date="2028-01-01")
    assert missing["sales_performance"]["requested_day"]["available"] is False
    answer = deterministic_answer("exact sales on 2028-01-01", {
        "business_snapshot": {"data_mode": "DEMO", "sales": {"purchases": 777, "net_revenue_paise": 999999}},
        "dataset_evidence": missing,
    }, "en")
    assert "Exact-date sales are unavailable (2028-01-01)" in answer
    assert "777 invoice-linked purchases" not in answer


def test_explicit_no_data_date_bypasses_optional_llm_and_reports_unavailable(env, monkeypatch):
    import app.api.copilot as route
    monkeypatch.setattr(route, "llm_answer", lambda *args, **kwargs: "Incorrectly substituting another day's sales.")
    res = env.client.post("/api/v1/copilot/chat", headers=env.h("MERCHANT_001"),
        json={"message": "Tell me exact sales for a date with no records.", "language": "en"})
    assert res.status_code == 200, res.text
    out = res.json()
    assert out["source"] == "PULSE_DATA_FALLBACK"
    assert "Exact-date sales are unavailable (date not provided)" in out["message"]
    assert "substituting another day" not in out["message"]


def test_requested_sales_date_parser_handles_dataset_demo_languages():
    from app.api.copilot import _requested_sales_date
    assert _requested_sales_date("How much did my store sell yesterday?") == "YESTERDAY"
    assert _requested_sales_date("कल मेरी दुकान की कुल बिक्री कितनी रही?") == "YESTERDAY"
    assert _requested_sales_date("Kal meri shop ki total sales kitni hui?") == "YESTERDAY"
    assert _requested_sales_date("Show sales for 2028-01-02") == "2028-01-02"
    assert _requested_sales_date("Tell me exact sales for a date with no records.") == "UNSPECIFIED"
