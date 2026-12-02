"""
Pre-Deployment & Market-Release End-to-End Platform Test Suite
=============================================================
Tests all critical production gates required before deploying and releasing the
X Sentiment Intelligence AI Platform into the market:

  1. API Contract & Health Probes (liveness, model readiness, OpenAPI schema)
  2. Full End-to-End Business Journeys:
       - Single Text / Explainability / Triage / Aspect Radar / Copilot Flow
       - Twitter/X Thread Harvesting / Public Opinion / Recommendations / Provenance
       - Batch CSV 50-Item Enterprise Ingestion & Bounds Enforcement
       - A/B Competitive Brand Benchmarking & Symmetry
  3. Robustness, Adversarial Input & Security Checks:
       - XSS / Script injection, SQLi patterns, HTML entities, Unicode, Emojis
       - Input length limits (too short, 2,000 char truncation, >5,000 char HTTP 422)
       - Error hygiene (no Python stack trace leaks, structured error JSON)
  4. CORS, Request Tracing Telemetry, Determinism & Multilingual Resilience
  5. Concurrency & Throughput Load Check (20 parallel predictions, P95 latency SLA)
  6. WCAG 2.1 AA Accessibility Contract Alignment
"""
from __future__ import annotations

import concurrent.futures
import time
import pytest
from fastapi.testclient import TestClient

from app.main import app

pytestmark = pytest.mark.requires_model


client = TestClient(app)


# ---------------------------------------------------------------------------
# 1. Operational Health, Telemetry & OpenAPI Gates
# ---------------------------------------------------------------------------


class TestOperationalHealthAndTelemetry:
    def test_root_and_liveness_probes(self):
        r_root = client.get("/")
        assert r_root.status_code == 200
        assert "running" in r_root.json().get("message", "").lower()

        r_live = client.get("/health/live")
        assert r_live.status_code == 200
        assert r_live.json() == {"status": "alive"}

    def test_readiness_probe_confirms_loaded_bert_model(self):
        r = client.get("/health/ready")
        assert r.status_code == 200
        data = r.json()
        assert data["status"] == "ready"
        assert data["model_loaded"] is True
        assert "Bert" in data["model_version"]

    def test_cors_preflight_allows_enterprise_frontend(self):
        r = client.options(
            "/api/v1/predict/explain",
            headers={
                "Origin": "http://localhost:3005",
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "content-type",
            },
        )
        assert r.status_code == 200
        assert r.headers.get("access-control-allow-origin") == "http://localhost:3005"

    def test_tracing_headers_and_openapi_complete(self):
        cid = "predeploy-e2e-trace-001"
        r = client.get("/openapi.json", headers={"X-Request-ID": cid})
        assert r.status_code == 200
        assert r.headers.get("X-Request-ID") == cid
        assert float(r.headers.get("X-Response-Time-Ms", -1)) >= 0
        paths = r.json()["paths"]
        required_paths = [
            "/predict",
            "/api/v1/predict",
            "/api/v1/predict/explain",
            "/api/v1/predict/batch",
            "/api/v1/social/tweet",
            "/api/v1/social/topic",
            "/api/v1/social/thread",
            "/api/v1/enterprise/copilot/chat",
            "/api/v1/enterprise/benchmark",
            "/api/v1/accessibility/report",
            "/api/v1/workspace/summary",
            "/api/v1/workspace/history",
            "/api/v1/workspace/alerts",
            "/api/v1/jobs",
            "/api/v1/jobs/batch",
            "/api/v1/jobs/thread",
        ]
        for path in required_paths:
            assert path in paths, f"Missing production endpoint in OpenAPI schema: {path}"

    def test_http_security_headers_present_on_api_responses(self):
        r = client.get("/health/ready")
        assert r.status_code == 200
        assert r.headers.get("X-Content-Type-Options") == "nosniff"
        assert r.headers.get("X-Frame-Options") == "DENY"
        assert r.headers.get("Referrer-Policy") == "strict-origin-when-cross-origin"
        assert r.headers.get("Cache-Control") == "no-store"
        assert float(r.headers.get("X-Response-Time-Ms", -1)) >= 0


# ---------------------------------------------------------------------------
# 2. Complete End-to-End Business Journeys
# ---------------------------------------------------------------------------


class TestEndToEndBusinessJourneys:
    def test_journey_billing_churn_crisis_to_copilot_resolution(self):
        """
        E2E Journey 1 (UI Quick Sample #1):
        Submit Churn & Billing Crisis -> /api/v1/predict/explain -> verify full
        triage, aspects, evidence, copilot payload -> send to /copilot/chat.
        """
        complaint = (
            "I was charged twice on my credit card and customer support took 4 days to reply. "
            "Unacceptable, I am canceling my subscription immediately!"
        )
        r = client.post("/api/v1/predict/explain", json={"text": complaint})
        assert r.status_code == 200
        data = r.json()

        # Verify complete contract expected by frontend page.js
        for key in (
            "sentiment", "confidence", "low_confidence", "probabilities",
            "model_version", "language", "language_status", "processing_status",
            "latency_ms", "evidence", "intelligence", "aria", "aspects", "triage", "copilot",
        ):
            assert key in data, f"/api/v1/predict/explain missing key: {key}"

        assert data["sentiment"] == "negative"
        assert data["language"] == "en"
        assert data["processing_status"] == "ok"
        assert data["triage"]["urgency"] == "Critical"
        assert data["triage"]["churn_risk"] == "High"

        aspect_ids = {a["aspect_id"] for a in data["aspects"]}
        assert "billing_pricing" in aspect_ids
        assert "customer_support" in aspect_ids
        assert "drafts" in data["copilot"] and "empathetic" in data["copilot"]["drafts"]
        assert "xintelligence" in data["copilot"]["drafts"]["empathetic"].lower()

        # Step 2: Hand off analyzed subject to AI Copilot Chat
        chat_res = client.post(
            "/api/v1/enterprise/copilot/chat",
            json={
                "message": "Draft an empathetic reply and list next action steps",
                "analyzed_text": complaint,
                "sentiment": data["sentiment"],
                "confidence": data["confidence"],
                "triage": data["triage"],
                "aspects": data["aspects"],
            },
        )
        assert chat_res.status_code == 200
        chat_data = chat_res.json()
        assert "Dear Valued Customer" in chat_data["reply"]
        assert chat_data["urgency"] == "Critical"

    def test_journey_all_five_ui_quick_scenarios(self):
        """E2E verify all 5 hero button scenarios shown in the UI screenshot."""
        ui_scenarios = [
            ("Churn & Billing Crisis", "I was charged twice on my credit card and customer support took 4 days to reply. Unacceptable, I am canceling my subscription immediately!", "negative"),
            ("Glowing Product Praise", "The new user interface update is blazingly fast and delightfully responsive! Our entire engineering team loves it.", "positive"),
            ("Bug & Latency Report", "The dashboard export feature crashed repeatedly this morning and API response time is noticeably slow.", "negative"),
            ("Sarcastic Review", "Oh wow, another 4-hour delay with zero updates from gate staff. Just wonderful service as always!", "negative"),
            ("Viral X Announcement", "Just tested the new AI copilot rollout. Super impressed with the zero-shot reasoning and multilingual accuracy. Major win!", "positive"),
        ]
        for label, text, expected in ui_scenarios:
            r = client.post("/api/v1/predict/explain", json={"text": text})
            assert r.status_code == 200, f"{label} HTTP failed"
            body = r.json()
            assert body["sentiment"] == expected, (
                f"UI scenario '{label}' predicted {body['sentiment']} ({body['confidence']:.1%}), expected {expected}"
            )
            assert body["language"] == "en", f"UI scenario '{label}' language misdetected: {body['language']}"

    def test_journey_x_thread_harvesting_and_grounded_report(self):
        """E2E Journey 2: Analyze public X post thread -> per-reply sentiment + recommendations + provenance."""
        r = client.post(
            "/api/v1/social/thread",
            json={
                "url": "https://x.com/techcorp/status/1827364591029384756",
                "max_replies": 10,
                "include_nested": True,
                "provider": "synthetic",
            },
        )
        assert r.status_code == 200
        thread = r.json()

        assert thread["root_post"]["sentiment"] in {"positive", "negative", "neutral"}
        assert len(thread["replies"]) == 10
        dist = thread["public_opinion"]["distribution"]
        assert dist["positive_count"] + dist["negative_count"] + dist["neutral_count"] == 10

        # Ensure sarcastic reply in synthetic pool ("Oh wow, another breaking change...") is caught!
        sarcastic_replies = [
            rep for rep in thread["replies"] if "Oh wow, another breaking change" in rep["text"]
        ]
        assert sarcastic_replies and sarcastic_replies[0]["sentiment"] == "negative"

        # Provenance & Grounding assertions (never omit access limitations)
        prov = thread["provenance"]
        assert prov["replies_collected"] == 10
        assert prov["total_replies_on_x"] >= 10
        assert 0 < prov["coverage_percentage"] <= 100.0
        assert len(thread["executive_recommendations"]) >= 1
        for rec in thread["executive_recommendations"]:
            assert rec["evidence_quote"], "Recommendation must stay strictly evidence-grounded"

    def test_journey_batch_50_enterprise_csv_upload(self):
        """E2E Journey 3: Maximum 50-item batch prediction + distribution math check."""
        batch = [
            "Fantastic speed, zero bugs, our team loves the v2.1 release!",
            "Double charged on my credit card and canceling immediately!",
            "The API returns JSON payloads over HTTPS.",
        ] * 16 + [
            "Oh wow, another 4-hour delay with zero updates. Just wonderful service!",
            "Monthly billing renews on the 15th of each month.",
        ]
        assert len(batch) == 50

        r = client.post("/api/v1/predict/batch", json={"texts": batch})
        assert r.status_code == 200
        body = r.json()
        assert body["total"] == 50
        assert len(body["predictions"]) == 50
        assert sum(body["summary"].values()) == pytest.approx(100.0, abs=0.2)
        assert body["batch_latency_ms"] > 0

        # 51 items must cleanly fail Pydantic schema validation
        r_over = client.post("/api/v1/predict/batch", json={"texts": batch + ["one more"]})
        assert r_over.status_code == 422

    def test_journey_ab_brand_compare_symmetry(self):
        """E2E Journey 4: Competitive A/B Benchmark and swap symmetry."""
        praise = "Blazingly fast UI, transparent pricing, and stellar customer support!"
        crisis = "Constant crashes, surprise price hike, and broken CSV exports. Worst service!"

        r1 = client.post(
            "/api/v1/enterprise/benchmark",
            json={"text_a": praise, "text_b": crisis, "label_a": "Brand X", "label_b": "Competitor Y"},
        )
        assert r1.status_code == 200
        d1 = r1.json()
        assert d1["winner"] == "Brand X"
        assert d1["delta"] > 0.5

        r2 = client.post(
            "/api/v1/enterprise/benchmark",
            json={"text_a": crisis, "text_b": praise, "label_a": "Competitor Y", "label_b": "Brand X"},
        )
        assert r2.status_code == 200
        d2 = r2.json()
        assert d2["winner"] == "Brand X"
        assert d2["delta"] == pytest.approx(-d1["delta"], abs=0.02)


# ---------------------------------------------------------------------------
# 3. Security, Boundary, Linguistic Edge Cases & Determinism
# ---------------------------------------------------------------------------


class TestSecurityBoundariesAndLinguisticGuards:
    def test_xss_sqli_unicode_and_emoji_payloads_do_not_crash_or_leak(self):
        adversarial_inputs = [
            "<script>alert('xss')</script> Terrible platform, completely broken!",
            "'; DROP TABLE users; -- Another outage and zero support response!",
            "Service &quot;amazing&quot; &amp; totally broken since yesterday 😡💔🔥",
            "🚀🎉🔥 Absolutely loving this new AI platform update! ❤️",
            "Zero-width\u200bspace\u200btest: terrible latency and endless timeouts",
            "@support Check https://t.co/abc123 #outage #billing charged twice!!",
        ]
        for text in adversarial_inputs:
            r = client.post("/api/v1/predict/explain", json={"text": text})
            assert r.status_code == 200
            body = r.json()
            assert body["sentiment"] in {"positive", "negative", "neutral", "uncertain"}
            assert "Traceback" not in str(body)

    def test_negation_and_substring_regression_controls(self):
        """Verify fixed word-boundary negation rules never corrupt genuine praise."""
        must_stay_positive = [
            "I love it now!",
            "Great innovation in AI analytics!",
            "We just announced another awesome milestone!",
            "No hidden fees, completely transparent pricing and amazing value!",
            "Great customer service as always!",
            "The dashboard is amazing!",
        ]
        for text in must_stay_positive:
            r = client.post("/api/v1/predict/explain", json={"text": text})
            assert r.status_code == 200
            body = r.json()
            assert body["sentiment"] == "positive", f"False flip on '{text}': got {body['sentiment']}"
            assert body["language"] == "en"

    def test_meta_documentation_not_flipped_negative(self):
        r = client.post(
            "/api/v1/predict/explain",
            json={"text": "The sarcasm module evaluates contrast tokens and rule matches after inference."},
        )
        assert r.status_code == 200
        assert r.json()["sentiment"] == "neutral"

    def test_explainability_never_contradicts_overridden_sentiment(self):
        """When sarcasm overrides positive BERT, reasoning must acknowledge override cleanly."""
        r = client.post(
            "/api/v1/predict/explain",
            json={"text": "Oh wow, another 4-hour delay with zero updates from gate staff. Just wonderful service as always!"},
        )
        assert r.status_code == 200
        body = r.json()
        assert body["sentiment"] == "negative"
        reason = body["evidence"]["confidence_reasoning"]["reason"]
        assert "Contextual override" in reason or "negative" in reason.lower()

    def test_boundary_lengths_and_error_hygiene(self):
        assert client.post("/api/v1/predict/explain", json={"text": "ab"}).status_code == 422
        assert client.post("/api/v1/predict/explain", json={"text": "x" * 2001}).status_code == 422
        assert client.post("/api/v1/predict", json={"text": "Good update! " * 170}).status_code == 200  # truncated at 2000 inside predictor
        assert client.post("/api/v1/predict", json={"text": "a" * 5001}).status_code == 422

        # Wrong HTTP verb / missing route must return structured Error JSON without stack trace
        r_405 = client.get("/api/v1/predict/explain")
        assert r_405.status_code == 405
        assert "request_id" in r_405.json()
        assert "Traceback" not in r_405.text

    def test_prediction_determinism_across_repeated_calls(self):
        text = "Amazing UI speed, transparent billing, and reliable API performance."
        r1 = client.post("/api/v1/predict", json={"text": text}).json()
        r2 = client.post("/api/v1/predict", json={"text": text}).json()
        assert r1["sentiment"] == r2["sentiment"]
        assert r1["confidence"] == r2["confidence"]
        assert r1["probabilities"] == r2["probabilities"]

    def test_accessibility_aria_contract_on_predictions(self):
        r_a11y = client.get("/api/v1/accessibility/report")
        assert r_a11y.status_code == 200
        assert r_a11y.json()["overall_status"] == "compliant"

        r_pred = client.post(
            "/api/v1/predict/explain",
            json={"text": "The customer support team solved our issue in five minutes!"},
        )
        body = r_pred.json()
        assert body["aria"]["content_language"] == body["language"]
        assert body["aria"]["focus_target"] == "#results-section"
        assert "Positive" in body["aria"]["sentiment_label"]


# ---------------------------------------------------------------------------
# 4. Concurrency & Load SLA Verification
# ---------------------------------------------------------------------------


class TestConcurrencyAndPerformanceSLA:
    def test_concurrent_20_requests_thread_safety_and_sla(self):
        texts = [
            "Fantastic onboarding and blazing fast sentiment results!",
            "Double billed twice this month and canceling immediately.",
            "Monthly renewal occurs on the 1st UTC.",
            "Oh wow, another 3-hour outage right before launch. Just wonderful!",
        ] * 5  # 20 parallel requests

        def _call(t: str):
            t0 = time.perf_counter()
            res = client.post("/api/v1/predict/explain", json={"text": t})
            return res.status_code, (time.perf_counter() - t0) * 1000.0, res.json().get("sentiment")

        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
            outcomes = list(pool.map(_call, texts))

        statuses = [o[0] for o in outcomes]
        latencies = sorted(o[1] for o in outcomes)
        assert all(s == 200 for s in statuses), f"Concurrent non-200 statuses detected: {statuses}"

        p95 = latencies[int(0.95 * (len(latencies) - 1))]
        assert p95 <= 2000.0, f"Concurrent 8-thread P95 latency {p95:.1f}ms exceeded 2000ms limit"
