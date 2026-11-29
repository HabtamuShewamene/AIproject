"""Versioned prediction router under /api/v1 (Phase 4 & 5)."""

from __future__ import annotations

import time
from collections import Counter
from typing import Optional
from fastapi import APIRouter, Header, HTTPException, status
from pydantic import BaseModel, Field

from app.config import MAX_BATCH_SIZE
from app.explainability import build_evidence_bundle
from app.main import enhanced_sentiment_analysis, TextRequest
from app.schemas import (
    BatchPredictionRequest,
    BatchPredictionResponse,
    SentimentPredictionResponse,
)
from app.storage_service import record_analysis, resolve_bearer_user

router = APIRouter(prefix="/api/v1", tags=["Predictions v1"])


@router.post(
    "/predict",
    response_model=SentimentPredictionResponse,
    summary="Predict single text sentiment",
    description="Analyzes single text input and returns calibrated polarity, probabilities, and intelligence context.",
)
def predict_v1(data: TextRequest):
    return enhanced_sentiment_analysis(data.text)


def _safe_record(analysis_type: str, label: str, payload: dict, authorization: Optional[str]) -> Optional[str]:
    try:
        user = resolve_bearer_user(authorization)
        return record_analysis(
            analysis_type,
            label,
            payload,
            user_id=user["sub"] if user else None,
        )
    except Exception:
        return None


@router.post(
    "/predict/batch",
    response_model=BatchPredictionResponse,
    summary="Batch sentiment prediction",
    description=f"Processes an array of texts (max {MAX_BATCH_SIZE}) and returns item predictions with aggregated distribution.",
)
def predict_batch_v1(
    data: BatchPredictionRequest,
    authorization: Optional[str] = Header(default=None),
):
    if len(data.texts) > MAX_BATCH_SIZE:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Batch size {len(data.texts)} exceeds maximum allowed limit of {MAX_BATCH_SIZE}.",
        )

    start_time = time.perf_counter()
    predictions = [enhanced_sentiment_analysis(text) for text in data.texts]
    batch_latency = round((time.perf_counter() - start_time) * 1000, 2)

    total = len(predictions)
    counts = Counter(p["sentiment"] for p in predictions)
    summary = {
        sentiment: round((counts[sentiment] / total) * 100, 2)
        for sentiment in ["positive", "neutral", "negative", "uncertain"]
        if counts[sentiment] > 0
    }

    payload = {
        "total": total,
        "predictions": predictions,
        "summary": summary,
        "batch_latency_ms": batch_latency,
    }
    payload["analysis_id"] = _safe_record(
        "batch",
        f"Batch ({total} items)",
        payload,
        authorization,
    )
    return payload


class EvidenceRequest(BaseModel):
    text: str = Field(..., min_length=3, max_length=2000, description="Text to analyze and explain")


@router.post(
    "/predict/explain",
    summary="Predict sentiment with full evidence explanation",
    description=(
        "Phase 5 endpoint: runs sentiment inference and returns a rich evidence bundle — "
        "sarcasm signals, keyword polarity, and confidence reasoning — alongside the standard prediction."
    ),
)
def predict_with_explanation(
    data: EvidenceRequest,
    authorization: Optional[str] = Header(default=None),
):
    result = enhanced_sentiment_analysis(data.text)
    response_payload = {
        "text": data.text,
        "original_text": result.get("original_text", data.text),
        "translated_text": result.get("translated_text", data.text),
        "language": result.get("language", "en"),
        "language_status": result.get("language_status", "unknown"),
        "processing_status": result.get("processing_status", "ok"),
        "latency_ms": result.get("latency_ms", 0.0),
        "sentiment": result.get("sentiment"),
        "sentiment_detail": result.get("sentiment_detail", result.get("sentiment")),
        "is_mixed": result.get("is_mixed", False),
        "mixed_breakdown": result.get("mixed_breakdown"),
        "confidence": result.get("confidence"),
        "low_confidence": result.get("low_confidence"),
        "probabilities": result.get("probabilities", {}),
        "model_version": result.get("model_version"),
        "evidence": result.get("evidence", {}),
        "intelligence": result.get("intelligence", {}),
        "aria": result.get("aria", {}),
        "aspects": result.get("aspects", []),
        "triage": result.get("triage", {}),
        "copilot": result.get("copilot", {}),
    }
    response_payload["analysis_id"] = _safe_record(
        "single",
        data.text,
        response_payload,
        authorization,
    )
    return response_payload
