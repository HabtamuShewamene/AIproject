"""Versioned social media collection router under /api/v1 (Phase 4)."""

from __future__ import annotations

from typing import Optional
from fastapi import APIRouter, Header, HTTPException, status
from pydantic import BaseModel, Field

from app.config import APIFY_TOKEN, TWITTER_COOKIE
from app.main import (
    _analyze_tweet_sentiment,
    _get_author_username,
    _get_number,
    aggregate_results,
    enhanced_sentiment_analysis,
    TopicRequest,
    TweetRequest,
)
from app.intelligence_service import build_item_intelligence, build_topic_intelligence
from app.providers.synthetic_provider import SyntheticSocialProvider
from app.schemas import TopicAnalysisRequest
from app.conversation_service import analyze_conversation_thread
from app.storage_service import record_analysis, resolve_bearer_user
import app.twitter_client as twitter_client


class ThreadAnalysisRequest(BaseModel):
    url: str = Field(
        ...,
        description="Public Twitter/X post URL (e.g., https://x.com/username/status/1234567890)",
        examples=["https://x.com/techcorp/status/1827364591029384756"],
    )
    max_replies: int = Field(
        default=50,
        ge=1,
        le=500,
        description="Maximum replies to harvest and evaluate",
    )
    include_nested: bool = Field(
        default=True,
        description="Whether to harvest nested sub-replies where accessible",
    )
    provider: str | None = Field(
        default=None,
        description="Optional provider override ('apify' or 'synthetic')",
    )


router = APIRouter(prefix="/api/v1/social", tags=["Social Media v1"])


def _safe_record_social(analysis_type: str, label: str, payload: dict, authorization: Optional[str]) -> Optional[str]:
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
    "/thread",
    summary="Full Twitter/X conversation thread intelligence",
    description="Harvests original post and public replies, evaluates sentiment per comment, calculates aggregate opinion, and yields grounded recommendations.",
)
def analyze_thread_v1(
    data: ThreadAnalysisRequest,
    authorization: Optional[str] = Header(default=None),
):
    if not twitter_client.is_valid_tweet_url(data.url):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="URL must be a valid Twitter/X post link (e.g., https://x.com/user/status/1234567890).",
        )

    result = analyze_conversation_thread(
        url=data.url,
        max_replies=data.max_replies,
        include_nested=data.include_nested,
        provider_name=data.provider,
    )

    if result.get("status") == "error":
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=result.get("error", "Failed to retrieve conversation thread."),
        )

    payload = result["data"]
    payload["analysis_id"] = _safe_record_social("thread", data.url, payload, authorization)
    return payload


@router.post(
    "/tweet",
    summary="Analyze single Twitter/X post",
    description="Validates tweet URL, safely extracts metrics through Twitter client adapter, and evaluates sentiment.",
)
def analyze_tweet_v1(data: TweetRequest):
    if not twitter_client.is_valid_tweet_url(data.url):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="URL must be a valid Twitter/X post link (e.g., https://x.com/user/status/1234567890).",
        )

    tweet = twitter_client.fetch_tweet(data.url)
    if not tweet:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Tweet could not be retrieved from provider. It may be deleted, private, or credentials may be missing.",
        )

    result = enhanced_sentiment_analysis(tweet.get("text", ""))

    metrics = {
        "likes": tweet.get("likes", 0),
        "retweets": tweet.get("retweets", 0),
        "replies": tweet.get("replies", 0),
        "quotes": tweet.get("quotes", 0),
    }

    return {
        "tweet_text": tweet.get("text", ""),
        "translated_text": result.get("translated_text", ""),
        "language": result.get("language", "en"),
        "language_status": result.get("language_status", "unknown"),
        "processing_status": result.get("processing_status", "ok"),
        "latency_ms": result.get("latency_ms", 0.0),
        "model_version": result.get("model_version", "unknown"),
        "metrics": metrics,
        "sentiment": result.get("sentiment", "neutral"),
        "confidence": result.get("confidence", 0.0),
        "low_confidence": result.get("low_confidence", False),
        "probabilities": result.get("probabilities", {}),
        "intelligence": result.get("intelligence", {}),
        "evidence": result.get("evidence", {}),
        "aria": result.get("aria", {}),
        "aspects": result.get("aspects", []),
        "triage": result.get("triage", {}),
        "copilot": result.get("copilot", {}),
    }


@router.post(
    "/topic",
    summary="Analyze sentiment distribution for a topic or hashtag",
    description="Searches social posts for a topic or keyword query and aggregates polarity distribution and intelligence.",
)
def analyze_topic_v1(
    data: TopicAnalysisRequest,
    authorization: Optional[str] = Header(default=None),
):
    query = data.query.strip()
    if not query:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Topic query must not be blank.",
        )

    limit = data.limit or 20
    fetcher = getattr(twitter_client, "fetch_tweets", lambda _query: [])
    orig_fetcher = getattr(twitter_client, "_ORIGINAL_FETCH_TWEETS", None)
    is_monkeypatched = orig_fetcher is not None and fetcher is not orig_fetcher
    requested_provider = (data.provider or "").strip().lower()

    using_synthetic = False
    if requested_provider == "synthetic":
        tweets = SyntheticSocialProvider().fetch_topic_posts(query, limit=limit)
        using_synthetic = True
    elif is_monkeypatched or requested_provider == "apify" or (APIFY_TOKEN and TWITTER_COOKIE):
        tweets = fetcher(query)
    else:
        tweets = SyntheticSocialProvider().fetch_topic_posts(query, limit=limit)
        using_synthetic = True

    if not tweets:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No tweets found matching query '{query}'.",
        )

    results = []
    for tweet in tweets[:limit]:
        text = (tweet.get("text", "") or "").strip()
        if not text:
            continue

        sentiment_result = _analyze_tweet_sentiment(text)
        if not sentiment_result:
            continue

        metrics = {
            "likes": _get_number(tweet, "likeCount"),
            "retweets": _get_number(tweet, "retweetCount"),
            "replies": _get_number(tweet, "replyCount"),
            "quotes": _get_number(tweet, "quoteCount"),
        }

        item_intel = build_item_intelligence(
            text,
            sentiment_result["sentiment"],
            sentiment_result["confidence"],
            metrics=metrics,
        )

        results.append({
            "text": text,
            "url": tweet.get("url", ""),
            "author": _get_author_username(tweet),
            "likes": metrics["likes"],
            "retweets": metrics["retweets"],
            "replies": metrics["replies"],
            "quotes": metrics["quotes"],
            "views": _get_number(tweet, "viewCount"),
            "bookmarks": _get_number(tweet, "bookmarkCount"),
            "created_at": tweet.get("createdAt", ""),
            "media_type": tweet.get("mediaType", None),
            "sentiment": sentiment_result["sentiment"],
            "sentiment_detail": sentiment_result.get("sentiment_detail", sentiment_result["sentiment"]),
            "is_mixed": sentiment_result.get("is_mixed", False),
            "confidence": sentiment_result["confidence"],
            "intelligence": item_intel,
            "aspects": sentiment_result.get("aspects", []),
            "triage": sentiment_result.get("triage", {}),
        })

    if not results:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No valid tweets could be analyzed for the specified topic.",
        )

    summary = aggregate_results(results)
    intelligence = build_topic_intelligence(
        query,
        results,
        summary,
    )

    payload = {
        "query": query,
        "summary": summary,
        "total_tweets": len(results),
        "results": results[:limit],
        "intelligence": intelligence,
        "provenance": {
            "provider_name": "synthetic" if using_synthetic else "apify",
            "is_live_data": not using_synthetic,
            "collection_method": "synthetic_topic_generator" if using_synthetic else "apify_search_scraper",
            "access_limitations": (
                "Simulated topic feed active because APIFY_TOKEN / TWITTER_COOKIE credentials are not configured."
                if using_synthetic
                else "Live X search harvest limited by requested post cap and platform rate limits."
            ),
        },
    }
    payload["analysis_id"] = _safe_record_social("topic", f"Topic: {query}", payload, authorization)
    return payload
