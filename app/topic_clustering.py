"""Group tweets into thematic keyword clusters."""

from __future__ import annotations

import re
from collections import Counter

from app.intelligence_cache import cached_intelligence

_STOP = {
    "the", "and", "for", "with", "that", "this", "from", "your", "you", "are",
    "was", "have", "has", "not", "but", "can", "will", "just", "about", "into",
    "https", "http", "com", "www", "rt", "via",
}

_THEME_SEEDS: dict[str, list[str]] = {
    "Billing & Pricing": ["price", "pricing", "cost", "subscription", "billing", "refund", "charge", "invoice", "plan", "tier"],
    "Reliability & Bugs": ["bug", "crash", "crashed", "error", "outage", "broken", "fail", "timeout", "issue", "fix"],
    "Performance & Latency": ["fast", "slow", "latency", "speed", "lag", "performance", "ms", "responsive", "turnaround"],
    "Customer Support": ["support", "service", "agent", "reply", "response", "ticket", "helpdesk", "onboarding"],
    "Security & Auth": ["auth", "token", "login", "saml", "security", "privacy", "soc2", "401", "403"],
    "Product & UX": ["ui", "ux", "dashboard", "mobile", "export", "csv", "dark", "feature", "layout", "design"],
    "AI & API": ["api", "sdk", "endpoint", "model", "gpt", "chatgpt", "llm", "copilot", "sarcasm", "sentiment", "webhook"],
    "Launches & Updates": ["launch", "shipped", "release", "update", "announcing", "rollout", "milestone", "upgrade"],
    "Competition": ["google", "anthropic", "claude", "gemini", "competitor", "alternative", "vendor", "benchmark"],
}


def _tokenize(text: str) -> list[str]:
    return [
        t.lower()
        for t in re.findall(r"[a-z0-9][a-z0-9'-]{2,}", (text or "").lower())
        if t.lower() not in _STOP
    ]


@cached_intelligence("topic_clusters", ttl=300)
def cluster_topics(tweets: list[dict], query: str = "") -> dict:
    valid_items = [t for t in tweets if t.get("text")]
    texts = [t["text"] for t in valid_items]
    if not texts:
        return {"query": query, "clusters": [], "total_posts": 0}

    counter: Counter = Counter()
    tokenized_items: list[tuple[set[str], str]] = []
    for item in valid_items:
        toks = _tokenize(item["text"])
        counter.update(toks)
        tokenized_items.append((set(toks), (item.get("sentiment") or "neutral").lower()))

    clusters = []
    assigned_tokens: set[str] = set()

    for theme, seeds in _THEME_SEEDS.items():
        matching_tokens = [tok for tok in counter if any(seed == tok or (len(seed) >= 4 and seed in tok) for seed in seeds)]
        volume = sum(counter[tok] for tok in matching_tokens)
        if volume <= 0:
            continue

        matched_docs = [sent for tok_set, sent in tokenized_items if tok_set & set(matching_tokens)]
        doc_count = max(len(matched_docs), 1)
        pos_c = matched_docs.count("positive")
        neg_c = matched_docs.count("negative")
        neu_c = matched_docs.count("neutral")

        top_kws = sorted(matching_tokens, key=lambda tok: counter[tok], reverse=True)[:5]
        assigned_tokens.update(top_kws)
        clusters.append({
            "name": theme,
            "volume": volume,
            "post_count": len(matched_docs),
            "keywords": top_kws,
            "sentiment_split": {
                "positive": round((pos_c / doc_count) * 100, 1),
                "negative": round((neg_c / doc_count) * 100, 1),
                "neutral": round((neu_c / doc_count) * 100, 1),
            },
        })

    # Residual top keywords as fallback themes if fewer than 6 structured clusters matched
    for word, count in counter.most_common(8):
        if word in assigned_tokens:
            continue
        if any(c["name"].lower() == word.lower() for c in clusters):
            continue
        matched_docs = [sent for tok_set, sent in tokenized_items if word in tok_set]
        doc_count = max(len(matched_docs), 1)
        clusters.append({
            "name": word.title(),
            "volume": count,
            "post_count": len(matched_docs),
            "keywords": [word],
            "sentiment_split": {
                "positive": round((matched_docs.count("positive") / doc_count) * 100, 1),
                "negative": round((matched_docs.count("negative") / doc_count) * 100, 1),
                "neutral": round((matched_docs.count("neutral") / doc_count) * 100, 1),
            },
        })
        if len(clusters) >= 8:
            break

    clusters.sort(key=lambda c: (c.get("post_count", 0), c["volume"]), reverse=True)

    return {
        "query": query,
        "clusters": clusters[:6],
        "total_posts": len(texts),
    }
