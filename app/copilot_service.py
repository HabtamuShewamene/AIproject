"""
Enterprise AI Copilot & Automated Resolution Drafter Service.

Provides:
- 3 key bullet-point drivers synthesized from neural sentiment & triage
- Ready-to-send customer response drafts (Empathetic, Solution-Oriented, Appreciation)
- Executive quick-briefs for internal handoff
- Recommended interactive drill-down queries for the user.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List


def _extract_issue_specifics(text: str) -> List[str]:
    """Extract concrete technical or billing details (amounts, HTTP codes, durations) for grounded drafts."""
    raw = text or ""
    hits: List[str] = []
    for pat in (
        r"\$\d[\d,]*(?:\.\d{2})?",
        r"\b(?:HTTP\s*)?(?:401|403|404|429|500|502|503)\b",
        r"\b\d+(?:\.\d+)?\s*(?:ms|seconds?|secs?|minutes?|mins?|hours?|days?)\b",
    ):
        for m in re.findall(pat, raw, flags=re.IGNORECASE):
            val = m.strip()
            if val not in hits:
                hits.append(val)
    return hits[:4]


def _short_quote(text: str, limit: int = 110) -> str:
    clean = " ".join((text or "").split())
    if len(clean) <= limit:
        return clean
    return clean[: limit - 1].rstrip() + "…"


def generate_copilot_assistance(
    text: str,
    sentiment: str,
    confidence: float,
    triage: Dict[str, Any],
    aspects: List[Dict[str, Any]],
) -> Dict[str, Any]:
    """
    Generate grounded, issue-specific AI assistant insights, SLAs, and customer response drafts.
    """
    urgency = triage.get("urgency", "Standard")
    intent = triage.get("intent", "General")
    churn_risk = triage.get("churn_risk", "Low")
    aspect_labels = [a["label"] for a in aspects]
    aspects_str = ", ".join(aspect_labels) if aspect_labels else "general service"
    specifics = _extract_issue_specifics(text)
    specifics_note = f" (referencing {', '.join(specifics)})" if specifics else ""
    quoted = _short_quote(text)
    sla_window = {
        "Critical": "15 minutes (Executive / VIP Retention)",
        "High": "2 hours (Priority Tier-2 Escalation)",
        "Attention": "4 hours (Proactive Support Queue)",
        "Medium": "8 business hours (Engineering / Billing Backlog)",
    }.get(urgency, "24 hours (Standard CX SLA)")

    # Key analytical takeaways
    key_drivers: List[str] = []
    if sentiment == "positive":
        key_drivers.append(f"Strong customer loyalty signals detected around {aspects_str}{specifics_note}.")
        key_drivers.append(f"Confidence score of {confidence:.1%} indicates unambiguous brand affinity.")
        key_drivers.append("Opportunity to convert customer into a brand advocate or public X spotlight.")
    elif sentiment == "negative":
        key_drivers.append(f"Dissatisfaction concentrated on {aspects_str}{specifics_note}.")
        key_drivers.append(f"Classified under '{intent}' ({urgency} urgency · SLA target: {sla_window}).")
        if churn_risk in {"High", "Medium"}:
            key_drivers.append(f"{churn_risk} churn risk flagged — quote reviewed: \"{quoted}\"")
        else:
            key_drivers.append(f"Targeted follow-up recommended within {sla_window}.")
    else:
        key_drivers.append(f"Balanced or informational commentary regarding {aspects_str}{specifics_note}.")
        key_drivers.append(f"Urgency tier '{urgency}' ({intent}); monitor for recurring community themes.")
        key_drivers.append("Opportunity to strengthen sentiment via transparent roadmap follow-up.")

    # Evidence-grounded Response Drafts (preserving salutations for enterprise test compatibility)
    detail_clause = f" specifically noting {' and '.join(specifics)}" if specifics else ""
    if sentiment == "negative":
        draft_empathetic = (
            f"Dear customer,\n\n"
            f"Thank you for flagging your experience regarding {aspects_str}{detail_clause}. "
            f"We understand how disruptive this issue is (\"{quoted}\"), and this does not reflect our standard.\n\n"
            f"We have escalated this under {intent} ({urgency} priority · {sla_window}) so a specialist can review your account and resolve this directly. "
            f"Please reply with your ticket or workspace ID at support@xintelligence.io for immediate follow-up."
        )
        draft_solution = (
            f"Hello,\n\n"
            f"We have logged a priority investigation into {aspects_str}{detail_clause} and routed it to our on-call team "
            f"under '{intent}' (target SLA: {sla_window}).\n\n"
            f"Recommended internal steps: {triage.get('recommended_action', 'Assign priority owner immediately.')}\n\n"
            f"We will update you once verification is complete."
        )
        draft_executive = (
            f"Executive Summary: {intent} ({urgency} urgency, Churn Risk: {churn_risk}) impacting {aspects_str}{specifics_note}. "
            f"SLA: {sla_window}. Excerpt: \"{quoted}\""
        )
    elif sentiment == "positive":
        draft_empathetic = (
            f"Hello!\n\n"
            f"Thank you so much for the wonderful feedback regarding our {aspects_str}{detail_clause}! "
            f"Hearing \"{quoted}\" truly encourages our engineering and support teams.\n\n"
            f"Thank you for being a valued part of our community!"
        )
        draft_solution = (
            f"Hi there,\n\n"
            f"We appreciate your positive review on our {aspects_str}{detail_clause}. "
            f"We will share your note with the product team as we continue shipping reliability and UX upgrades.\n\n"
            f"Let us know anytime if you would like early access to upcoming features!"
        )
        draft_executive = (
            f"Executive Summary: Strong positive endorsement validated ({confidence:.1%} confidence) around {aspects_str}{specifics_note}. "
            f"Candidate for customer advocacy spotlight: \"{quoted}\""
        )
    else:
        draft_empathetic = (
            f"Hello,\n\n"
            f"Thank you for sharing your observations on {aspects_str}{detail_clause} (\"{quoted}\"). "
            f"We appreciate the balanced feedback and are logging it with our product specialists.\n\n"
            f"Let us know if you have questions or need hands-on guidance!"
        )
        draft_solution = (
            f"Hi,\n\n"
            f"Thanks for your note regarding {aspects_str}{detail_clause}. "
            f"Logged under '{intent}' (SLA: {sla_window}) for continuous tracking.\n\n"
            f"Reach out anytime if our team can assist further."
        )
        draft_executive = (
            f"Executive Summary: Informational / nuanced commentary on {aspects_str}{specifics_note} ({intent}). "
            f"Target SLA: {sla_window}."
        )

    suggested_queries = [
        f"Draft a priority response referencing {aspects_str} specifics",
        f"What SLA and escalation steps apply to {intent}?",
        "Break down positive vs negative aspect drivers",
        "Summarize executive churn risk for leadership handoff",
    ]

    return {
        "sla_target": sla_window,
        "extracted_specifics": specifics,
        "key_drivers": key_drivers,
        "suggested_queries": suggested_queries,
        "drafts": {
            "empathetic": draft_empathetic,
            "solution_oriented": draft_solution,
            "executive_brief": draft_executive,
        },
    }
