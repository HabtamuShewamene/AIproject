"""Conversation intelligence orchestrator (Blueprint Modules 2, 4, 5, 6).

Coordinates post + reply thread retrieval, multi-stage AI sentiment analysis,
engagement weighting, topic clustering, and evidence-grounded recommendations.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from app.providers.base import ConversationDataset, ReplyData
from app.providers.factory import get_social_provider
from app.topic_clustering import cluster_topics


def _sentiment_to_numeric(sentiment: str) -> float:
    if sentiment == "positive":
        return 1.0
    if sentiment == "negative":
        return -1.0
    return 0.0


def analyze_conversation_thread(
    url: str,
    max_replies: int = 50,
    include_nested: bool = True,
    provider_name: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Full end-to-end Twitter/X conversation thread intelligence pipeline.
    """
    from app.main import enhanced_sentiment_analysis
    provider = get_social_provider(provider_name)
    dataset: Optional[ConversationDataset] = provider.fetch_conversation(
        url=url,
        max_replies=max_replies,
        include_nested=include_nested,
    )

    if not dataset:
        return {
            "status": "error",
            "error": f"Failed to retrieve conversation thread using provider '{provider.provider_name}'. Post may be private or deleted.",
            "data": None,
        }

    original = dataset.original_post
    replies = dataset.replies
    prov = dataset.provenance

    # 1. Analyze Root Post
    root_sentiment = enhanced_sentiment_analysis(original.text)

    # 2. Analyze Every Reply Individually
    analyzed_replies = []
    positive_count = 0
    negative_count = 0
    neutral_count = 0

    total_engagement_weight = 0.0
    weighted_sentiment_sum = 0.0
    mixed_count = 0
    emotion_counts: Dict[str, int] = {}

    frequently_repeated_complaints: List[dict] = []
    frequently_repeated_praise: List[dict] = []

    for r in replies:
        analysis = enhanced_sentiment_analysis(r.text)
        sentiment = analysis.get("sentiment", "neutral")
        confidence = analysis.get("confidence", 0.0)
        is_mixed = bool(analysis.get("is_mixed", False))
        triage = analysis.get("triage", {})
        primary_emotion = (analysis.get("intelligence", {}).get("emotion", {}) or {}).get("primary", "Neutral")
        emotion_counts[primary_emotion] = emotion_counts.get(primary_emotion, 0) + 1

        if sentiment == "positive":
            positive_count += 1
        elif sentiment == "negative":
            negative_count += 1
        else:
            neutral_count += 1
        if is_mixed:
            mixed_count += 1

        # Weight by engagement (likes + retweets*2 + 1 base)
        weight = float(r.metrics.likes + (r.metrics.retweets * 2) + 1)
        total_engagement_weight += weight
        weighted_sentiment_sum += (_sentiment_to_numeric(sentiment) * weight)

        # Grounded sentiment/triage selection (captures sarcasm & silent outages without polluting praise)
        if sentiment == "negative" or triage.get("urgency_level", 0) >= 2:
            frequently_repeated_complaints.append({
                "reply_id": r.reply_id,
                "author": r.author_username,
                "text": r.text,
                "likes": r.metrics.likes,
                "urgency": triage.get("urgency", "Standard"),
                "weight": weight,
            })
        elif sentiment == "positive":
            frequently_repeated_praise.append({
                "reply_id": r.reply_id,
                "author": r.author_username,
                "text": r.text,
                "likes": r.metrics.likes,
                "weight": weight,
            })

        analyzed_replies.append({
            "reply_id": r.reply_id,
            "parent_id": r.parent_id,
            "author": r.author_username,
            "text": r.text,
            "sentiment": sentiment,
            "sentiment_detail": analysis.get("sentiment_detail", sentiment),
            "is_mixed": is_mixed,
            "emotion": primary_emotion,
            "confidence": confidence,
            "aspects": analysis.get("aspects", []),
            "triage": triage,
            "metrics": {
                "likes": r.metrics.likes,
                "retweets": r.metrics.retweets,
                "replies": r.metrics.replies,
            },
            "is_nested": r.is_nested,
            "depth": r.depth,
        })

    frequently_repeated_complaints.sort(key=lambda item: item.get("weight", 0), reverse=True)
    frequently_repeated_praise.sort(key=lambda item: item.get("weight", 0), reverse=True)

    # 3. Public Opinion Analytics (Blueprint Module 4)
    total_analyzed = len(analyzed_replies)
    if total_analyzed > 0:
        positive_pct = round((positive_count / total_analyzed) * 100, 2)
        negative_pct = round((negative_count / total_analyzed) * 100, 2)
        neutral_pct = round((neutral_count / total_analyzed) * 100, 2)
        mixed_pct = round((mixed_count / total_analyzed) * 100, 2)
        weighted_score = round(weighted_sentiment_sum / total_engagement_weight, 3) if total_engagement_weight > 0 else 0.0
    else:
        positive_pct = 0.0
        negative_pct = 0.0
        neutral_pct = 0.0
        mixed_pct = 0.0
        weighted_score = 0.0

    # Determine overall public stance
    if positive_pct >= 55.0:
        overall_stance = "Predominantly Positive"
    elif negative_pct >= 45.0:
        overall_stance = "Predominantly Negative"
    elif abs(positive_pct - negative_pct) <= 15.0 and (positive_pct + negative_pct) > 50.0:
        overall_stance = "Polarized / Divided"
    else:
        overall_stance = "Neutral / Mixed"

    # 4. Topic Extraction from replies (Blueprint Module 5)
    cluster_res = cluster_topics(analyzed_replies) if analyzed_replies else {}
    extracted_topics = cluster_res.get("clusters", []) if isinstance(cluster_res, dict) else []

    # 5. Grounded AI Recommendations (Blueprint Module 6)
    recommendations = _generate_grounded_recommendations(
        overall_stance=overall_stance,
        negative_pct=negative_pct,
        positive_pct=positive_pct,
        complaints=frequently_repeated_complaints,
        praise=frequently_repeated_praise,
        topics=extracted_topics,
    )

    return {
        "status": "ok",
        "error": None,
        "data": {
            "root_post": {
                "post_id": original.post_id,
                "url": original.url,
                "text": original.text,
                "author": original.author_username,
                "author_name": original.author_name,
                "verified": original.author_verified,
                "created_at": original.created_at,
                "metrics": {
                    "likes": original.metrics.likes,
                    "retweets": original.metrics.retweets,
                    "replies": original.metrics.replies,
                    "quotes": original.metrics.quotes,
                    "views": original.metrics.views,
                },
                "sentiment": root_sentiment.get("sentiment"),
                "sentiment_detail": root_sentiment.get("sentiment_detail", root_sentiment.get("sentiment")),
                "is_mixed": root_sentiment.get("is_mixed", False),
                "confidence": root_sentiment.get("confidence"),
                "emotion": (root_sentiment.get("intelligence", {}).get("emotion", {}) or {}).get("primary", "Neutral"),
                "aspects": root_sentiment.get("aspects", []),
                "triage": root_sentiment.get("triage", {}),
            },
            "public_opinion": {
                "overall_stance": overall_stance,
                "total_analyzed_comments": total_analyzed,
                "distribution": {
                    "positive_percentage": positive_pct,
                    "negative_percentage": negative_pct,
                    "neutral_percentage": neutral_pct,
                    "mixed_percentage": mixed_pct,
                    "positive_count": positive_count,
                    "negative_count": negative_count,
                    "neutral_count": neutral_count,
                    "mixed_count": mixed_count,
                },
                "emotion_distribution": emotion_counts,
                "engagement_weighted_sentiment_score": weighted_score,
                "weighted_interpretation": (
                    "Net Positive Audience Reception"
                    if weighted_score > 0.15
                    else "Net Negative Audience Resistance"
                    if weighted_score < -0.15
                    else "Balanced Public Reaction"
                ),
            },
            "topic_intelligence": {
                "topics": extracted_topics[:5],
                "top_complaints": frequently_repeated_complaints[:5],
                "top_praise": frequently_repeated_praise[:5],
            },
            "executive_recommendations": recommendations,
            "replies": analyzed_replies,
            "provenance": {
                "source_url": prov.source_url,
                "provider_name": prov.provider_name,
                "collected_at": prov.collected_at,
                "total_replies_on_x": prov.total_replies_on_x,
                "replies_collected": prov.replies_collected,
                "coverage_percentage": prov.coverage_percentage,
                "is_complete": prov.is_complete,
                "collection_method": prov.collection_method,
                "access_limitations": prov.access_limitations,
            },
        },
    }


def _generate_grounded_recommendations(
    overall_stance: str,
    negative_pct: float,
    positive_pct: float,
    complaints: List[dict],
    praise: List[dict],
    topics: List[dict],
) -> List[dict]:
    """Generate strictly grounded recommendations referencing real cluster themes and highest-impact comments."""
    recs = []
    neg_topics = [
        t["name"]
        for t in topics
        if isinstance(t.get("sentiment_split"), dict) and t["sentiment_split"].get("negative", 0) >= 35
    ]
    top_neg_theme = ", ".join(neg_topics[:2]) if neg_topics else "service quality"

    if negative_pct >= 30.0 or len(complaints) > 0:
        top_complaint = complaints[0]["text"] if complaints else "Multiple critical responses identified"
        recs.append({
            "priority": "Critical" if negative_pct >= 45.0 else "High",
            "focus_area": f"Mitigate Dissatisfaction in {top_neg_theme}",
            "finding": f"{negative_pct}% negative community reception across analyzed replies, led by '{top_neg_theme}'.",
            "recommended_action": f"Publish an official response and engineering/billing fix addressing {top_neg_theme}.",
            "evidence_quote": top_complaint,
            "supporting_comments_count": len(complaints),
        })

    if positive_pct >= 35.0 and len(praise) > 0:
        top_praise = praise[0]["text"]
        pos_topics = [
            t["name"]
            for t in topics
            if isinstance(t.get("sentiment_split"), dict) and t["sentiment_split"].get("positive", 0) >= 40
        ]
        top_pos_theme = ", ".join(pos_topics[:2]) if pos_topics else "product experience"
        recs.append({
            "priority": "Medium",
            "focus_area": f"Amplify Advocacy in {top_pos_theme}",
            "finding": f"{positive_pct}% positive reception highlighting strengths in {top_pos_theme}.",
            "recommended_action": "Engage top advocates, spotlight verified testimonials, and sustain release momentum.",
            "evidence_quote": top_praise,
            "supporting_comments_count": len(praise),
        })

    if not recs:
        recs.append({
            "priority": "Standard",
            "focus_area": "Ongoing Audience Monitoring",
            "finding": f"Overall stance is {overall_stance} with no acute crisis thresholds breached.",
            "recommended_action": "Continue tracking comment sentiment over the next 24-48 hours.",
            "evidence_quote": "Feedback remains evenly distributed without concentrated complaints.",
            "supporting_comments_count": 0,
        })

    return recs
