"""
Enterprise Aspect-Based Sentiment Analysis (ABSA) & Business Triage Service.

Provides:
- Multi-dimensional aspect extraction (Product, Support, Billing, Performance, Logistics)
- Churn risk assessment & urgency grading (Normal, Attention, Critical, Escalation)
- Intent classification (Bug Report, Feature Request, Billing Issue, Churn Threat, Praise)
- Actionable operational recommendations for executive and support teams.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional


# ---------------------------------------------------------------------------
# Enterprise Aspect Lexicons
# ---------------------------------------------------------------------------

ASPECT_DEFINITIONS: Dict[str, Dict[str, Any]] = {
    "product_features": {
        "label": "Product & Capabilities",
        "icon": "Package",
        "keywords": [
            "feature", "features", "tool", "function", "functionality", "quality",
            "update", "version", "capability", "settings", "option", "button",
            "integration", "api", "model", "accuracy", "algorithm", "output",
        ],
    },
    "customer_support": {
        "label": "Customer Support",
        "icon": "Headphones",
        "keywords": [
            "support", "service", "agent", "representative", "helpdesk", "ticket",
            "reply", "response", "replied", "waited", "waiting", "helped",
            "rude", "friendly", "empathy", "resolved", "unhelpful", "email",
        ],
    },
    "billing_pricing": {
        "label": "Pricing & Billing",
        "icon": "CreditCard",
        "keywords": [
            "price", "pricing", "cost", "expensive", "cheap", "charge", "charged",
            "bill", "billing", "subscription", "plan", "fee", "fees", "refund",
            "receipt", "invoice", "overpriced", "worth", "money", "dollar", "card",
        ],
    },
    "performance_ux": {
        "label": "Performance & UX",
        "icon": "Zap",
        "keywords": [
            "slow", "fast", "speed", "lag", "latency", "crash", "crashed", "bug",
            "error", "freeze", "down", "outage", "glitch", "ui", "ux", "design",
            "interface", "mobile", "desktop", "load", "loading", "blazing", "smooth",
        ],
    },
    "fulfillment_logistics": {
        "label": "Fulfillment & Delivery",
        "icon": "Truck",
        "keywords": [
            "shipping", "ship", "delivery", "delivered", "package", "transit",
            "arrived", "delay", "delayed", "late", "tracking", "lost", "damaged",
            "courier", "order", "status",
        ],
    },
}

CHURN_INTENT_PATTERNS = [
    r"\b(canceling|cancelling|cancel my|cancel our|cancel subscription|unsubscrib\w*|delete my account|going to (?:a )?competitor|switching to (?:a )?(?:competitor|rival|alternative)|migrating (?:away|to a competitor))\b",
    r"\b(waste of money|rip off|ripoff|never using again|worst service|lawsuit|attorney|legal action|disputing with my bank|chargeback)\b",
    r"\b(done with this|goodbye)\b",
]

BUG_PATTERNS = [
    r"\b(bug|bugs|error|errors|crash|crashed|crashes|crashing|broken|fail|fails|failed|failing|exception|freeze|freezes|froze|freezing|stuck|glitch|glitches|regression|timeout|times out|timed out|outage|memory leak|oom|deadlock|stack trace|corrupt|corrupted|corrupts|data loss)\b",
    r"\b(500|502|503|401|403|404|429)\b(?:\s+(?:error|errors|status|response|responses))?",
    r"\bdown for \d+",
]

SEVERE_INCIDENT_RE = re.compile(
    r"\b(500|502|503|outage|down for \d+|data loss|memory leak|oom|stack trace|deadlock)\b",
    re.I,
)

FEATURE_REQUEST_PATTERNS = [
    r"\b(please add|would love|wish there was|feature request|could you add|need a way to|suggestion)\b",
]

BILLING_PATTERNS = [
    r"\b(charged twice|double[- ]?charged|overcharged|refund|unauthorized charge|billing error|billing dispute|billing nightmare|cancel subscription|hidden fees?|collections|past[- ]due notice)\b",
]

ACTIVE_RESOLUTION_RELIEF_RE = re.compile(
    r"\b(zero bugs|no bugs|no errors|zero errors|zero downtime|no downtime|no hidden fees|"
    r"bug was fixed|fixed in|hotfix|resolved within|patched|refunds are processed|refund policy|"
    r"cancel flow is simple|error handling never leaks|no crashes)\b",
    re.I,
)


# ---------------------------------------------------------------------------
# Aspect Extraction Logic
# ---------------------------------------------------------------------------

def extract_aspects(text: str, base_sentiment: str, confidence: float) -> List[Dict[str, Any]]:
    """
    Extract business aspects present in text and evaluate their localized sentence-level polarity.
    """
    lower = text.lower()
    clauses = re.split(r"[.!?\n;]+|\b(?:but|however|although|yet)\b", text, flags=re.IGNORECASE)
    aspect_results: List[Dict[str, Any]] = []

    pos_cues = {
        "great", "good", "love", "loves", "loved", "amazing", "smooth", "fast",
        "blazing", "blazingly", "excellent", "superb", "helpful", "delighted",
        "responsive", "clean", "intuitive", "reliable", "stable",
    }
    neg_cues = {
        "bad", "slow", "terrible", "awful", "horrible", "broken", "delayed", "delay",
        "rude", "expensive", "overpriced", "poor", "unacceptable", "bug", "bugs",
        "error", "errors", "crash", "crashed", "crashes", "crashing", "timeout",
        "outage", "freeze", "lag", "overcharged", "refund", "unresponsive", "401", "500",
    }
    negators = {"not", "never", "no", "isn't", "wasn't", "aren't", "don't", "doesn't", "didn't", "can't", "cannot", "won't"}

    for key, spec in ASPECT_DEFINITIONS.items():
        matched_words = [w for w in spec["keywords"] if re.search(rf"\b{re.escape(w)}\b", lower)]
        if not matched_words:
            continue

        # Score local sentiment strictly within clauses mentioning this aspect
        aspect_pos = 0
        aspect_neg = 0
        for clause in clauses:
            c_lower = clause.lower()
            if not any(re.search(rf"\b{re.escape(w)}\b", c_lower) for w in matched_words):
                continue
            tokens = re.findall(r"[a-z0-9']+", c_lower)
            for idx, tok in enumerate(tokens):
                prev = tokens[idx - 1] if idx > 0 else ""
                if tok in pos_cues:
                    if prev in negators:
                        aspect_neg += 1
                    else:
                        aspect_pos += 1
                elif tok in neg_cues:
                    if prev in {"no", "zero"} and tok in {"bug", "bugs", "error", "errors", "lag", "delay", "outage"}:
                        aspect_pos += 1
                    else:
                        aspect_neg += 1

        # Fallback to base sentiment if no explicit sentiment cues appeared in the aspect clause
        if aspect_pos > aspect_neg:
            polarity = "positive"
            score = 0.85
        elif aspect_neg > aspect_pos:
            polarity = "negative"
            score = -0.85
        else:
            if base_sentiment == "positive":
                polarity = "positive"
                score = round(confidence, 2)
            elif base_sentiment == "negative":
                polarity = "negative"
                score = round(-confidence, 2)
            else:
                polarity = "neutral"
                score = 0.0

        aspect_results.append({
            "aspect_id": key,
            "label": spec["label"],
            "icon": spec["icon"],
            "polarity": polarity,
            "score": score,
            "matched_keywords": matched_words[:4],
        })

    return aspect_results


# ---------------------------------------------------------------------------
# Business Triage & Urgency Evaluation
# ---------------------------------------------------------------------------

def evaluate_business_triage(text: str, sentiment: str, confidence: float) -> Dict[str, Any]:
    """
    Evaluate operational urgency, churn risk, intent category, and recommended resolution action.
    """
    lower = text.lower()

    # Detect Churn Threat, Billing, Bug & Feature Signals
    has_relief = sentiment == "positive" or bool(ACTIVE_RESOLUTION_RELIEF_RE.search(lower))
    is_churn_threat = (not has_relief) and any(re.search(pat, lower, re.I) for pat in CHURN_INTENT_PATTERNS)
    is_bug = (not has_relief) and any(re.search(pat, lower, re.I) for pat in BUG_PATTERNS)
    is_severe_bug = is_bug and bool(SEVERE_INCIDENT_RE.search(lower))
    is_feature_req = any(re.search(pat, lower, re.I) for pat in FEATURE_REQUEST_PATTERNS)
    is_billing_issue = (not has_relief) and any(re.search(pat, lower, re.I) for pat in BILLING_PATTERNS)

    # Urgency & Churn Risk Tier
    # NOTE: Churn, billing, and bug triage must escalate even when the neural
    # classifier predicts 'neutral' (matter-of-fact technical/billing tickets).
    if is_churn_threat:
        urgency = "Critical"
        urgency_level = 4
        churn_risk = "High"
        intent = "Customer Churn Risk"
        recommended_action = "Trigger immediate VIP customer retention outreach and assign a senior customer success manager."
    elif is_billing_issue:
        urgency = "High"
        urgency_level = 3
        churn_risk = "Medium"
        intent = "Billing & Refund Dispute"
        recommended_action = "Route to Billing Department with priority expedite flag for refund review."
    elif is_bug:
        urgency = "High" if is_severe_bug else "Medium"
        urgency_level = 3 if is_severe_bug else 2
        churn_risk = "Medium" if is_severe_bug else "Low"
        intent = "Product Defect / Bug Report"
        recommended_action = (
            "Page on-call SRE/Engineering immediately and attach customer workspace trace to active incident."
            if is_severe_bug
            else "File ticket in Engineering backlog and link user contact to incident report."
        )
    elif is_feature_req:
        urgency = "Low"
        urgency_level = 1
        churn_risk = "None"
        intent = "Product Feature Request"
        recommended_action = "Log user insight in Product Management roadmapping portal for triage."
    elif sentiment == "positive" and confidence >= 0.85:
        urgency = "Low"
        urgency_level = 0
        churn_risk = "None"
        intent = "Brand Advocacy & Praise"
        recommended_action = "Share review with Marketing for social proof highlight or case study quote."
    elif sentiment == "negative":
        urgency = "Attention"
        urgency_level = 2
        churn_risk = "Medium"
        intent = "General Dissatisfaction"
        recommended_action = "Send standard empathetic customer support reply within standard SLA."
    else:
        urgency = "Standard"
        urgency_level = 1
        churn_risk = "None"
        intent = "Informational / Neutral Feedback"
        recommended_action = "No immediate operational escalation required; archive in sentiment analytics."

    # Executive Takeaway 1-liner
    if sentiment == "positive":
        takeaway = f"Customer expressed strong satisfaction (confidence {confidence:.0%}) with high brand affinity."
    elif urgency == "Critical":
        takeaway = "Active churn risk detected: customer expresses intent to leave or discontinue service."
    elif sentiment == "negative" or is_bug or is_billing_issue:
        takeaway = f"Operational risk detected ({intent}) requiring prompt engagement to de-escalate."
    else:
        takeaway = "Balanced or neutral feedback with low risk of customer attrition."

    return {
        "urgency": urgency,
        "urgency_level": urgency_level,
        "churn_risk": churn_risk,
        "intent": intent,
        "recommended_action": recommended_action,
        "executive_takeaway": takeaway,
    }
