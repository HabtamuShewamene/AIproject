"""
Enterprise End-to-End Multi-Topic Sentiment Evaluation & Benchmark Suite
========================================================================
Tests all 5 enterprise scenario categories (>= 300 strong cases per topic,
>= 1,500 cases total) end-to-end through ``enhanced_sentiment_analysis``
and computes full pre-deployment market-readiness metrics:

  - Dataset integrity (>= 300 cases per category, zero duplicates, all 3 labels)
  - Accuracy, Macro Precision, Macro Recall / Sensitivity, Macro Specificity, Macro F1
  - Weighted Precision, Weighted Recall / Sensitivity, Weighted Specificity, Weighted F1
  - Per-class (positive / negative / neutral) Precision, Recall, Sensitivity, Specificity, F1
  - Confusion Matrix (including explicit 'uncertain' abstention column — zero cases omitted)
  - Confidence Analysis: Mean, Std, Median, Correct vs Incorrect mean confidence
  - Confidence Calibration Tiers (High >= 90%, Moderate 70-89%, Low 45-69%, Abstained < 45%)
  - Expected Calibration Error (ECE) & Multi-Class Brier Score
  - Abstention / Low-Confidence Rate
  - End-to-End Inference Latency (Mean, P50, P95, P99 ms) & Throughput (cases/sec)

Run standalone full report + JSON export:
    python tests/test_enterprise_e2e.py

Run pytest statistical & deployment-gate checks:
    pytest tests/test_enterprise_e2e.py -v --tb=short
"""
from __future__ import annotations

import json
import math
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Tuple

import pytest

pytestmark = pytest.mark.requires_model

# Allow running standalone
ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR))

from app.main import enhanced_sentiment_analysis  # noqa: E402
from tests.enterprise_cases.churn_billing import CHURN_BILLING_CASES  # noqa: E402
from tests.enterprise_cases.glowing_praise import GLOWING_PRAISE_CASES  # noqa: E402
from tests.enterprise_cases.bug_latency import BUG_LATENCY_CASES  # noqa: E402
from tests.enterprise_cases.sarcastic_review import SARCASTIC_CASES  # noqa: E402
from tests.enterprise_cases.viral_x import VIRAL_X_CASES  # noqa: E402

CATEGORIES: Dict[str, List[Tuple[str, str]]] = {
    "Churn & Billing Crisis": CHURN_BILLING_CASES,
    "Glowing Product Praise": GLOWING_PRAISE_CASES,
    "Bug & Latency Report": BUG_LATENCY_CASES,
    "Sarcastic Review": SARCASTIC_CASES,
    "Viral X Announcement": VIRAL_X_CASES,
}

LABELS = ["positive", "negative", "neutral"]
PRED_COLUMNS = ["positive", "negative", "neutral", "uncertain", "error"]
REPORT_OUTPUT_PATH = ROOT_DIR / "results" / "enterprise_predeployment_metrics.json"


# ── Metrics Helpers ──────────────────────────────────────────────────────────

def _safe_div(a: float, b: float) -> float:
    return a / b if b > 0 else 0.0


def _percentile(sorted_vals: List[float], pct: float) -> float:
    if not sorted_vals:
        return 0.0
    k = (len(sorted_vals) - 1) * (pct / 100.0)
    f = math.floor(k)
    c = math.ceil(k)
    if f == c:
        return round(sorted_vals[int(k)], 2)
    return round(sorted_vals[f] * (c - k) + sorted_vals[c] * (k - f), 2)


def _mean(vals: List[float]) -> float:
    return round(sum(vals) / len(vals), 4) if vals else 0.0


def _std(vals: List[float]) -> float:
    if not vals:
        return 0.0
    m = sum(vals) / len(vals)
    return round(math.sqrt(sum((x - m) ** 2 for x in vals) / len(vals)), 4)


def compute_metrics(results: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Compute full classification, sensitivity/specificity, calibration, and latency metrics."""
    total = len(results)
    correct = sum(1 for r in results if r["predicted"] == r["expected"])
    accuracy = _safe_div(correct, total)

    # Full confusion matrix including 'uncertain' and 'error' predictions
    cm: Dict[str, Dict[str, int]] = {
        lbl: {col: 0 for col in PRED_COLUMNS} for lbl in LABELS
    }
    for r in results:
        exp = r["expected"]
        pred = r["predicted"] if r["predicted"] in PRED_COLUMNS else "error"
        if exp in cm:
            cm[exp][pred] += 1

    per_class: Dict[str, Dict[str, Any]] = {}
    for label in LABELS:
        tp = cm[label][label]
        fp = sum(cm[other][label] for other in LABELS if other != label)
        # False negatives include cases predicted as another label OR 'uncertain'/'error'
        fn = sum(cm[label][col] for col in PRED_COLUMNS if col != label)
        tn = sum(
            cm[other][col]
            for other in LABELS
            if other != label
            for col in PRED_COLUMNS
            if col != label
        )

        precision = _safe_div(tp, tp + fp)
        recall = _safe_div(tp, tp + fn)       # Sensitivity / TPR
        specificity = _safe_div(tn, tn + fp)  # TNR
        f1 = _safe_div(2 * precision * recall, precision + recall)
        support = sum(cm[label].values())

        per_class[label] = {
            "tp": tp,
            "fp": fp,
            "fn": fn,
            "tn": tn,
            "precision": round(precision, 4),
            "recall": round(recall, 4),
            "sensitivity": round(recall, 4),
            "specificity": round(specificity, 4),
            "f1_score": round(f1, 4),
            "support": support,
        }

    n_cls = len(LABELS)
    macro_precision = _safe_div(sum(per_class[l]["precision"] for l in LABELS), n_cls)
    macro_recall = _safe_div(sum(per_class[l]["recall"] for l in LABELS), n_cls)
    macro_specificity = _safe_div(sum(per_class[l]["specificity"] for l in LABELS), n_cls)
    macro_f1 = _safe_div(sum(per_class[l]["f1_score"] for l in LABELS), n_cls)

    total_support = sum(per_class[l]["support"] for l in LABELS)
    weighted_precision = _safe_div(
        sum(per_class[l]["precision"] * per_class[l]["support"] for l in LABELS), total_support
    )
    weighted_recall = _safe_div(
        sum(per_class[l]["recall"] * per_class[l]["support"] for l in LABELS), total_support
    )
    weighted_specificity = _safe_div(
        sum(per_class[l]["specificity"] * per_class[l]["support"] for l in LABELS), total_support
    )
    weighted_f1 = _safe_div(
        sum(per_class[l]["f1_score"] * per_class[l]["support"] for l in LABELS), total_support
    )

    # Confidence statistics & tier breakdown
    confidences = [float(r["confidence"]) for r in results]
    correct_confs = [float(r["confidence"]) for r in results if r["correct"]]
    wrong_confs = [float(r["confidence"]) for r in results if not r["correct"]]
    low_conf_count = sum(1 for r in results if r.get("low_confidence", False) or r["predicted"] == "uncertain")
    error_count = sum(1 for r in results if r["predicted"] == "error")
    translation_fail_count = sum(
        1 for r in results if r.get("processing_status") == "translation_failed"
    )

    tiers = {
        "high (>=90%)": [r for r in results if r["confidence"] >= 0.90],
        "moderate (70-89%)": [r for r in results if 0.70 <= r["confidence"] < 0.90],
        "low (45-69%)": [r for r in results if 0.45 <= r["confidence"] < 0.70],
        "abstained (<45%)": [r for r in results if r["confidence"] < 0.45],
    }
    confidence_tiers = {}
    for tier_name, tier_rows in tiers.items():
        cnt = len(tier_rows)
        acc = _safe_div(sum(1 for x in tier_rows if x["correct"]), cnt)
        confidence_tiers[tier_name] = {
            "count": cnt,
            "share": round(_safe_div(cnt, total), 4),
            "accuracy": round(acc, 4),
        }

    # Expected Calibration Error (10 bins) & Multi-Class Brier Score
    ece = 0.0
    brier_sum = 0.0
    for b in range(10):
        lo, hi = b * 0.1, (b + 1) * 0.1
        bin_rows = [
            r for r in results
            if (lo <= r["confidence"] < hi) or (b == 9 and r["confidence"] == 1.0)
        ]
        if bin_rows:
            bin_acc = sum(1 for r in bin_rows if r["correct"]) / len(bin_rows)
            bin_conf = sum(r["confidence"] for r in bin_rows) / len(bin_rows)
            ece += (len(bin_rows) / max(total, 1)) * abs(bin_acc - bin_conf)

    for r in results:
        probs = r.get("probabilities") or {}
        if probs:
            for lbl in LABELS:
                y = 1.0 if r["expected"] == lbl else 0.0
                p = float(probs.get(lbl, 0.0))
                brier_sum += (p - y) ** 2
        else:
            brier_sum += 1.0
    brier_score = round(_safe_div(brier_sum, total), 4)

    latencies = sorted(float(r.get("e2e_latency_ms", 0.0)) for r in results)
    sorted_confs = sorted(confidences)
    median_conf = round(_percentile([c * 100 for c in sorted_confs], 50.0) / 100.0, 4) if sorted_confs else 0.0

    return {
        "total": total,
        "correct": correct,
        "errors": error_count,
        "translation_failures": translation_fail_count,
        "accuracy": round(accuracy, 4),
        "macro_precision": round(macro_precision, 4),
        "macro_recall": round(macro_recall, 4),
        "macro_sensitivity": round(macro_recall, 4),
        "macro_specificity": round(macro_specificity, 4),
        "macro_f1_score": round(macro_f1, 4),
        "weighted_precision": round(weighted_precision, 4),
        "weighted_recall": round(weighted_recall, 4),
        "weighted_sensitivity": round(weighted_recall, 4),
        "weighted_specificity": round(weighted_specificity, 4),
        "weighted_f1_score": round(weighted_f1, 4),
        "per_class": per_class,
        "confusion_matrix": cm,
        "confidence": {
            "mean": _mean(confidences),
            "std": _std(confidences),
            "median": median_conf,
            "min": round(min(confidences), 4) if confidences else 0.0,
            "max": round(max(confidences), 4) if confidences else 0.0,
            "mean_correct": _mean(correct_confs),
            "mean_incorrect": _mean(wrong_confs),
            "low_confidence_count": low_conf_count,
            "low_confidence_rate": round(_safe_div(low_conf_count, total), 4),
            "ece": round(ece, 4),
            "brier_score": brier_score,
            "tiers": confidence_tiers,
        },
        "latency_ms": {
            "mean": round(sum(latencies) / len(latencies), 2) if latencies else 0.0,
            "p50": _percentile(latencies, 50.0),
            "p95": _percentile(latencies, 95.0),
            "p99": _percentile(latencies, 99.0),
            "max": round(max(latencies), 2) if latencies else 0.0,
        },
    }


# ── Core Runner ──────────────────────────────────────────────────────────────

def run_category(name: str, cases: List[Tuple[str, str]]) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    results: List[Dict[str, Any]] = []
    for text, expected in cases:
        t0 = time.perf_counter()
        try:
            pred = enhanced_sentiment_analysis(text)
            e2e_ms = round((time.perf_counter() - t0) * 1000, 2)
            predicted = pred.get("sentiment", "unknown")
            confidence = float(pred.get("confidence", 0.0))
            low_conf = bool(pred.get("low_confidence", False))
            probabilities = pred.get("probabilities", {})
            proc_status = pred.get("processing_status", "ok")
            lang = pred.get("language", "unknown")
            probs_sum = sum(float(v) for v in probabilities.values()) if probabilities else 0.0
            contract_valid = (
                predicted in {"positive", "negative", "neutral", "uncertain"}
                and 0.0 <= confidence <= 1.0
                and 0.99 <= probs_sum <= 1.01
                and isinstance(pred.get("evidence"), dict)
                and isinstance(pred.get("triage"), dict)
                and isinstance(pred.get("aspects"), list)
                and isinstance(pred.get("copilot"), dict)
                and isinstance(pred.get("aria"), dict)
            )
        except Exception as exc:
            e2e_ms = round((time.perf_counter() - t0) * 1000, 2)
            predicted = "error"
            confidence = 0.0
            low_conf = False
            probabilities = {}
            proc_status = f"exception:{type(exc).__name__}"
            lang = "error"
            contract_valid = False

        results.append({
            "category": name,
            "text": text,
            "expected": expected,
            "predicted": predicted,
            "confidence": confidence,
            "low_confidence": low_conf,
            "probabilities": probabilities,
            "processing_status": proc_status,
            "language": lang,
            "e2e_latency_ms": e2e_ms,
            "contract_valid": contract_valid,
            "correct": predicted == expected,
        })

    metrics = compute_metrics(results)
    return results, metrics


# ── Dataset Integrity Tests (>= 300 per category, zero duplicates) ──────────

class TestEnterpriseDatasetIntegrity:
    """Validate dataset volume, uniqueness, label coverage, and text quality."""

    @pytest.mark.parametrize("category_name", list(CATEGORIES.keys()))
    def test_at_least_300_cases_per_topic(self, category_name: str):
        cases = CATEGORIES[category_name]
        assert len(cases) >= 300, (
            f"Category '{category_name}' has {len(cases)} cases; requires at least 300."
        )

    @pytest.mark.parametrize("category_name", list(CATEGORIES.keys()))
    def test_balanced_three_class_coverage(self, category_name: str):
        cases = CATEGORIES[category_name]
        counts = {lbl: sum(1 for _, exp in cases if exp == lbl) for lbl in LABELS}
        for lbl, cnt in counts.items():
            assert cnt >= 90, (
                f"Category '{category_name}' label '{lbl}' has only {cnt} cases (expected >= 90)."
            )

    def test_zero_duplicate_cases_globally(self):
        seen: Dict[str, str] = {}
        duplicates = []
        for cat, cases in CATEGORIES.items():
            for text, label in cases:
                assert label in LABELS, f"Invalid label '{label}' in {cat}"
                assert len(text.strip()) >= 10, f"Too short enterprise case in {cat}: {text!r}"
                if text in seen:
                    duplicates.append((cat, seen[text], text[:80]))
                seen[text] = cat
        assert not duplicates, f"Found {len(duplicates)} duplicate cases: {duplicates[:5]}"


# ── Single-Pass Module Fixture for All 1,500+ Cases ─────────────────────────

@pytest.fixture(scope="module")
def enterprise_evaluation():
    """Evaluate all 1,500+ enterprise cases once and return per-category + global metrics."""
    enhanced_sentiment_analysis("Warmup prediction text for model initialization.")

    all_results: List[Dict[str, Any]] = []
    cat_metrics: Dict[str, Dict[str, Any]] = {}
    t_start = time.perf_counter()

    for name, cases in CATEGORIES.items():
        results, metrics = run_category(name, cases)
        cat_metrics[name] = metrics
        all_results.extend(results)

    total_wall_s = round(time.perf_counter() - t_start, 2)
    global_metrics = compute_metrics(all_results)
    global_metrics["wall_time_seconds"] = total_wall_s
    global_metrics["throughput_cases_per_sec"] = round(
        len(all_results) / max(total_wall_s, 0.001), 2
    )

    REPORT_OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "total_cases": len(all_results),
        "categories": cat_metrics,
        "global": global_metrics,
    }
    REPORT_OUTPUT_PATH.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    return all_results, cat_metrics, global_metrics


# ── Enterprise Pre-Deployment Threshold & Contract Tests ─────────────────────

class TestContractAndZeroFailureExecution:
    """Every single case across all 1,500+ tests must execute without error or schema drift."""

    def test_zero_runtime_exceptions_and_valid_contracts(self, enterprise_evaluation):
        all_results, _, gm = enterprise_evaluation
        assert gm["errors"] == 0, f"Encountered {gm['errors']} runtime inference errors!"
        invalid = [r for r in all_results if not r["contract_valid"]]
        assert not invalid, (
            f"{len(invalid)} cases failed full prediction contract validation: {invalid[:3]}"
        )

    def test_no_spurious_english_translation_failures(self, enterprise_evaluation):
        _, _, gm = enterprise_evaluation
        assert gm["translation_failures"] == 0, (
            f"{gm['translation_failures']} ASCII English test cases triggered translation_failed!"
        )


class TestGlobalPreDeploymentMetrics:
    """Global metrics across all 5 enterprise categories (>= 1,500 cases)."""

    def test_global_accuracy(self, enterprise_evaluation):
        _, _, gm = enterprise_evaluation
        assert gm["accuracy"] >= 0.60, f"Global accuracy {gm['accuracy']:.2%} < 60% floor."

    def test_global_macro_metrics(self, enterprise_evaluation):
        _, _, gm = enterprise_evaluation
        assert gm["macro_precision"] >= 0.55, f"Macro Precision {gm['macro_precision']:.4f} < 0.55"
        assert gm["macro_recall"] >= 0.55, f"Macro Recall {gm['macro_recall']:.4f} < 0.55"
        assert gm["macro_sensitivity"] >= 0.55, f"Macro Sensitivity {gm['macro_sensitivity']:.4f} < 0.55"
        assert gm["macro_specificity"] >= 0.70, f"Macro Specificity {gm['macro_specificity']:.4f} < 0.70"
        assert gm["macro_f1_score"] >= 0.55, f"Macro F1 {gm['macro_f1_score']:.4f} < 0.55"

    def test_per_class_sensitivity_specificity_and_f1(self, enterprise_evaluation):
        _, _, gm = enterprise_evaluation
        for lbl in LABELS:
            pc = gm["per_class"][lbl]
            assert pc["precision"] >= 0.45, f"{lbl} precision {pc['precision']} < 0.45"
            assert pc["recall"] >= 0.45, f"{lbl} recall/sensitivity {pc['recall']} < 0.45"
            assert pc["specificity"] >= 0.60, f"{lbl} specificity {pc['specificity']} < 0.60"
            assert pc["f1_score"] >= 0.45, f"{lbl} F1 {pc['f1_score']} < 0.45"

    def test_confidence_calibration_and_abstention(self, enterprise_evaluation):
        _, _, gm = enterprise_evaluation
        conf = gm["confidence"]
        assert conf["mean"] >= 0.55, f"Mean confidence {conf['mean']:.2%} < 55%"
        assert conf["mean_correct"] > conf["mean_incorrect"], (
            f"Poor calibration: correct conf ({conf['mean_correct']:.2%}) <= "
            f"wrong conf ({conf['mean_incorrect']:.2%})"
        )
        assert conf["low_confidence_rate"] <= 0.15, (
            f"Abstention rate {conf['low_confidence_rate']:.2%} exceeds 15%"
        )
        assert conf["ece"] <= 0.30, f"ECE {conf['ece']} exceeds 0.30"

    def test_end_to_end_latency_sla(self, enterprise_evaluation):
        _, _, gm = enterprise_evaluation
        lat = gm["latency_ms"]
        assert lat["p95"] <= 500.0, f"P95 inference latency {lat['p95']}ms exceeds 500ms SLA"


class TestPerCategoryFloors:
    """Each of the 5 enterprise scenarios must meet baseline quality floors."""

    @pytest.mark.parametrize("category_name", list(CATEGORIES.keys()))
    def test_category_baseline_metrics(self, enterprise_evaluation, category_name: str):
        _, cat_metrics, _ = enterprise_evaluation
        m = cat_metrics[category_name]
        assert m["total"] >= 300
        assert m["accuracy"] >= 0.55, f"{category_name} accuracy {m['accuracy']:.2%} < 55%"
        assert m["macro_f1_score"] >= 0.50, f"{category_name} macro F1 {m['macro_f1_score']:.4f} < 0.50"
        assert m["errors"] == 0


# ── Standalone Report Printer ────────────────────────────────────────────────

def _fmt_pct(val: float) -> str:
    return f"{val * 100:.2f}%"


def _fmt_float(val: float) -> str:
    return f"{val:.4f}"


def print_full_report() -> Dict[str, Any]:
    """Execute all 1,500+ enterprise cases, print full metrics, and save JSON artifact."""
    print("\n" + "=" * 88)
    print(" X INTELLIGENCE — ENTERPRISE PRE-DEPLOYMENT & MARKET READINESS BENCHMARK")
    print("=" * 88)

    enhanced_sentiment_analysis("Warmup prediction text for model initialization.")

    all_results: List[Dict[str, Any]] = []
    cat_metrics: Dict[str, Dict[str, Any]] = {}
    t_total_start = time.perf_counter()

    for name, cases in CATEGORIES.items():
        print(f"\n{'─' * 88}")
        print(f" CATEGORY: {name}  ({len(cases)} test cases)")
        print(f"{'─' * 88}")
        t0 = time.perf_counter()
        results, m = run_category(name, cases)
        elapsed = time.perf_counter() - t0
        cat_metrics[name] = m
        all_results.extend(results)

        print(f" Accuracy             : {_fmt_pct(m['accuracy'])} ({m['correct']}/{m['total']})")
        print(f" Macro Precision/Rec  : {_fmt_float(m['macro_precision'])} / {_fmt_float(m['macro_recall'])}")
        print(f" Macro Sensitivity/Spc: {_fmt_float(m['macro_sensitivity'])} / {_fmt_float(m['macro_specificity'])}")
        print(f" Macro F1 / WeightedF1: {_fmt_float(m['macro_f1_score'])} / {_fmt_float(m['weighted_f1_score'])}")
        print(
            f" Confidence Mean ± Std: {_fmt_pct(m['confidence']['mean'])} ± {_fmt_pct(m['confidence']['std'])} "
            f"(Correct: {_fmt_pct(m['confidence']['mean_correct'])}, Wrong: {_fmt_pct(m['confidence']['mean_incorrect'])})"
        )
        print(
            f" Calibration ECE/Brier: ECE={m['confidence']['ece']:.4f}, Brier={m['confidence']['brier_score']:.4f}, "
            f"Abstained={_fmt_pct(m['confidence']['low_confidence_rate'])}"
        )
        print(
            f" Latency (mean/p50/95): {m['latency_ms']['mean']}ms / {m['latency_ms']['p50']}ms / "
            f"{m['latency_ms']['p95']}ms (Wall: {elapsed:.1f}s)"
        )

        print(f"\n {'Class':<10} {'Prec':>8} {'Recall':>8} {'Sensit.':>8} {'Specif.':>8} {'F1':>8} {'Supp':>6}")
        print(f" {'─'*10} {'─'*8} {'─'*8} {'─'*8} {'─'*8} {'─'*8} {'─'*6}")
        for label in LABELS:
            pc = m["per_class"][label]
            print(
                f" {label:<10} "
                f"{pc['precision']:>8.4f} {pc['recall']:>8.4f} "
                f"{pc['sensitivity']:>8.4f} {pc['specificity']:>8.4f} "
                f"{pc['f1_score']:>8.4f} {pc['support']:>6d}"
            )

        print("\n Confusion Matrix (rows=expected, cols=predicted):")
        cm = m["confusion_matrix"]
        print(f" {'':>10} " + " ".join(f"{col:>10}" for col in PRED_COLUMNS[:4]))
        for lbl in LABELS:
            print(f" {lbl:>10} " + " ".join(f"{cm[lbl][col]:>10}" for col in PRED_COLUMNS[:4]))

    total_wall_s = round(time.perf_counter() - t_total_start, 2)
    gm = compute_metrics(all_results)
    gm["wall_time_seconds"] = total_wall_s
    gm["throughput_cases_per_sec"] = round(len(all_results) / max(total_wall_s, 0.001), 2)

    print(f"\n{'=' * 88}")
    print(f" GLOBAL SUMMARY — {gm['total']} Enterprise Test Cases Across 5 Categories")
    print(f"{'=' * 88}")
    print(f" Accuracy             : {_fmt_pct(gm['accuracy'])} ({gm['correct']}/{gm['total']})")
    print(f" Macro Precision      : {gm['macro_precision']:.4f}   | Weighted: {gm['weighted_precision']:.4f}")
    print(f" Macro Recall (Sens.) : {gm['macro_recall']:.4f}   | Weighted: {gm['weighted_recall']:.4f}")
    print(f" Macro Specificity    : {gm['macro_specificity']:.4f}   | Weighted: {gm['weighted_specificity']:.4f}")
    print(f" Macro F1-Score       : {gm['macro_f1_score']:.4f}   | Weighted: {gm['weighted_f1_score']:.4f}")
    print(
        f" Mean Conf ± Std      : {_fmt_pct(gm['confidence']['mean'])} ± {_fmt_pct(gm['confidence']['std'])} "
        f"(Median: {_fmt_pct(gm['confidence']['median'])})"
    )
    print(f" Correct vs Wrong Conf: {_fmt_pct(gm['confidence']['mean_correct'])} vs {_fmt_pct(gm['confidence']['mean_incorrect'])}")
    print(f" ECE / Brier Score    : {gm['confidence']['ece']:.4f} / {gm['confidence']['brier_score']:.4f}")
    print(f" Low-Conf / Abstain   : {gm['confidence']['low_confidence_count']} ({_fmt_pct(gm['confidence']['low_confidence_rate'])})")
    print(f" Runtime Errors/Trans : Errors={gm['errors']}, TranslationFails={gm['translation_failures']}")
    print(f" Latency P50/P95/P99  : {gm['latency_ms']['p50']}ms / {gm['latency_ms']['p95']}ms / {gm['latency_ms']['p99']}ms")
    print(f" Throughput           : {gm['throughput_cases_per_sec']} cases/sec (Wall: {total_wall_s}s)")

    print(f"\n {'Class':<10} {'Prec':>8} {'Recall':>8} {'Sensit.':>8} {'Specif.':>8} {'F1':>8} {'TP':>5} {'FP':>5} {'FN':>5} {'Supp':>6}")
    print(f" {'─'*10} {'─'*8} {'─'*8} {'─'*8} {'─'*8} {'─'*8} {'─'*5} {'─'*5} {'─'*5} {'─'*6}")
    for label in LABELS:
        pc = gm["per_class"][label]
        print(
            f" {label:<10} "
            f"{pc['precision']:>8.4f} {pc['recall']:>8.4f} "
            f"{pc['sensitivity']:>8.4f} {pc['specificity']:>8.4f} "
            f"{pc['f1_score']:>8.4f} {pc['tp']:>5d} {pc['fp']:>5d} {pc['fn']:>5d} {pc['support']:>6d}"
        )

    print("\n Confidence Tier Breakdown:")
    for t_name, t_vals in gm["confidence"]["tiers"].items():
        print(
            f"   {t_name:<18}: {t_vals['count']:>4d} cases ({t_vals['share']*100:>5.1f}%) "
            f"| Tier Accuracy: {t_vals['accuracy']*100:>5.1f}%"
        )

    print("\n Global Confusion Matrix (rows=expected, cols=predicted):")
    gcm = gm["confusion_matrix"]
    print(f" {'':>10} " + " ".join(f"{col:>10}" for col in PRED_COLUMNS[:4]))
    for lbl in LABELS:
        print(f" {lbl:>10} " + " ".join(f"{gcm[lbl][col]:>10}" for col in PRED_COLUMNS[:4]))

    REPORT_OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    REPORT_OUTPUT_PATH.write_text(
        json.dumps(
            {
                "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                "total_cases": len(all_results),
                "categories": cat_metrics,
                "global": gm,
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    print(f"\n Saved full JSON metrics artifact to: {REPORT_OUTPUT_PATH}")
    print("=" * 88 + "\n")
    return gm


if __name__ == "__main__":
    print_full_report()
