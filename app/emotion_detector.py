"""Irony-aware and negation-aware emotion detection layered on sentiment."""

from __future__ import annotations

import re

from app.sentiment_rules import contains_sarcasm, has_negated_positive

EMOTIONS = [
    "Joy",
    "Trust",
    "Frustration",
    "Anger",
    "Disappointment",
    "Sadness",
    "Fear",
    "Surprise",
    "Disgust",
    "Neutral",
]

_EMOTION_LEXICON: dict[str, list[str]] = {
    "Joy": ["love", "happy", "joy", "excited", "amazing", "wonderful", "great", "fantastic", "delighted", "thrilled", "awesome"],
    "Trust": ["reliable", "transparent", "honest", "helpful", "clean", "stable", "impressed", "recommend", "solid"],
    "Frustration": ["slow", "broken", "crash", "crashed", "crashing", "delay", "delayed", "wait", "waiting", "bug", "timeout", "stuck", "unacceptable", "annoying"],
    "Anger": ["angry", "mad", "furious", "hate", "rage", "outraged", "irritated", "ripoff", "lawsuit", "canceling", "cancelling"],
    "Disappointment": ["disappointed", "disappointing", "useless", "underwhelming", "letdown", "misleading", "regression", "ignored"],
    "Sadness": ["sad", "depressed", "heartbroken", "miserable", "unhappy", "crying", "grief"],
    "Fear": ["afraid", "scared", "worried", "anxious", "terrified", "nervous", "panic", "fear", "breach", "outage"],
    "Surprise": ["wow", "shocked", "surprised", "unexpected", "unbelievable", "omg", "whoa"],
    "Disgust": ["disgusting", "gross", "nasty", "revolting", "repulsive", "vile", "awful", "terrible", "horrible"],
}


def _score_emotions(text: str, *, is_negative_context: bool = False) -> dict[str, float]:
    lower = (text or "").lower()
    scores = {emotion: 0.0 for emotion in EMOTIONS}

    for emotion, words in _EMOTION_LEXICON.items():
        # Do not attribute false Joy/Trust on ironic or negative complaints ("Love how it crashes")
        if is_negative_context and emotion in {"Joy", "Trust"}:
            continue
        for word in words:
            if re.search(rf"\b{re.escape(word)}\b", lower):
                scores[emotion] += 1.5

    return scores


def detect_emotion(text: str, sentiment: str = "neutral") -> dict:
    lower = (text or "").lower()
    sentiment = (sentiment or "neutral").lower()
    is_sarcastic = bool(contains_sarcasm(lower))
    is_negated_pos = bool(has_negated_positive(lower))
    is_negative_context = sentiment == "negative" or is_sarcastic or is_negated_pos

    scores = _score_emotions(text, is_negative_context=is_negative_context)

    if is_sarcastic and sentiment == "negative":
        scores["Frustration"] += 1.5
        scores["Disappointment"] += 1.0
    elif is_negated_pos:
        scores["Disappointment"] += 1.25
        scores["Frustration"] += 0.75

    if sentiment == "negative" and max(scores["Anger"], scores["Frustration"], scores["Sadness"], scores["Disappointment"]) == 0:
        scores["Frustration"] += 1.0
    elif sentiment == "positive" and not is_negative_context and scores["Joy"] == 0 and scores["Trust"] == 0:
        scores["Joy"] += 1.0

    # Sarcastic complaints with "wow" shouldn't lead with neutral Surprise over Frustration/Anger
    if is_negative_context and scores["Surprise"] > 0 and scores["Frustration"] > 0:
        scores["Surprise"] *= 0.5

    ranked = sorted(scores.items(), key=lambda item: item[1], reverse=True)
    primary, top_score = ranked[0]

    if top_score == 0:
        primary = "Neutral"
        scores["Neutral"] = 1.0

    total = sum(v for v in scores.values() if v > 0) or 1.0
    secondary = ranked[1][0] if len(ranked) > 1 and ranked[1][1] > 0 else None

    return {
        "primary": primary,
        "secondary": secondary,
        "scores": {k: round(v, 2) for k, v in scores.items()},
        "distribution": {k: round(v / total, 4) for k, v in scores.items() if v > 0},
        "label": primary,
    }
