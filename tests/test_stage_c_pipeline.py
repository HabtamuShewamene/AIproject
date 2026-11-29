"""Tests for Stage-C domain dataset preparation, zero-leakage firewall, and training helpers."""
from __future__ import annotations

import pandas as pd

from src.prepare_stage_c import (
    ENTERPRISE_DOMAIN_EXAMPLES,
    collect_held_out_texts,
    has_leakage,
    normalize_text,
    prepare_stage_c_datasets,
)
from src.train_stage_c import compute_metrics, load_stage_c_split


def test_stage_c_domain_corpus_is_balanced_and_clean():
    counts = {0: 0, 1: 0, 2: 0}
    seen = set()
    for text, label in ENTERPRISE_DOMAIN_EXAMPLES:
        assert label in counts
        assert len(text.strip()) >= 15
        norm = normalize_text(text)
        assert norm not in seen, f"Duplicate domain training text: {text}"
        seen.add(norm)
        counts[label] += 1

    assert counts[0] >= 100
    assert counts[1] >= 100
    assert counts[2] >= 100


def test_leakage_firewall_rejects_held_out_enterprise_cases():
    forbidden_norms, forbidden_tokens = collect_held_out_texts()
    assert len(forbidden_norms) >= 1500

    # Must catch exact match from held-out enterprise set
    assert has_leakage(
        "Oh wow, another 4-hour delay with zero updates from gate staff. Just wonderful service as always!",
        forbidden_norms,
        forbidden_tokens,
    )
    # Independent unseen sentence passes cleanly
    assert not has_leakage(
        "Kubernetes evicted three pods during midnight batch analytics processing.",
        forbidden_norms,
        forbidden_tokens,
    )


def test_prepare_stage_c_datasets_produces_balanced_non_overlapping_splits(tmp_path):
    manifest = prepare_stage_c_datasets(
        tweeteval_per_class_train=200,
        tweeteval_per_class_val=30,
        domain_repeat=2,
        out_train_path=tmp_path / "stage_c_train.csv",
        out_val_path=tmp_path / "stage_c_val.csv",
        manifest_path=tmp_path / "stage_c_manifest.json",
    )
    assert manifest["zero_overlap_verified"] is True
    assert manifest["train_rows"] > 0 and manifest["val_rows"] > 0

    train_counts = manifest["train_label_counts"]
    assert abs(train_counts["0"] - train_counts["1"]) <= 90
    assert abs(train_counts["1"] - train_counts["2"]) <= 90
