"""Social-aware entity extraction (companies, products, people, locations, @mentions, #hashtags, $cashtags)."""

from __future__ import annotations

import re

_KNOWN_COMPANIES = [
    "OpenAI",
    "Google",
    "Microsoft",
    "Apple",
    "Meta",
    "Amazon",
    "AWS",
    "Tesla",
    "Nvidia",
    "Anthropic",
    "Twitter",
    "X",
    "Stripe",
    "Cloudflare",
    "Datadog",
    "Vercel",
    "GitHub",
    "Twilio",
    "Slack",
    "Salesforce",
    "Zendesk",
    "XIntelligence",
    "SentiAI",
]

_KNOWN_LOCATIONS = [
    "San Francisco",
    "New York",
    "London",
    "Seattle",
    "Austin",
    "Tokyo",
    "Paris",
    "Berlin",
    "California",
    "Silicon Valley",
    "Europe",
    "North America",
    "Africa",
]

_PRODUCT_PATTERN = re.compile(
    r"\b(GPT-?\d+(?:\.\d+)?|ChatGPT|Claude|Gemini|Copilot|iPhone\s*\d*|Android|"
    r"Aspect Radar|Thread Intelligence|SentiAI|X Intelligence)\b",
    re.I,
)

# Require multi-word proper names OR honorific + name so sentence openers aren't flagged as people
_MULTIWORD_PERSON_RE = re.compile(
    r"\b([A-Z][a-z]{1,20}\s+[A-Z][a-z]{1,20}(?:\s+[A-Z][a-z]{1,20})?)\b"
)
_TITLED_PERSON_RE = re.compile(
    r"\b(?:Agent|Manager|Dr|Mr|Ms|Mrs|CEO|CTO|Founder|Engineer)\s+([A-Z][a-z]{2,20})\b"
)
_MENTION_RE = re.compile(r"(?<![A-Za-z0-9_])@([A-Za-z0-9_]{1,30})")
_HASHTAG_RE = re.compile(r"(?<![A-Za-z0-9_])#([A-Za-z][A-Za-z0-9_]{1,40})")
_CASHTAG_RE = re.compile(r"(?<![A-Za-z0-9_])\$([A-Z]{1,6})\b")

_NON_PERSON_MULTI_TOKENS = {
    "San Francisco", "New York", "Silicon Valley", "North America",
    "Thread Intelligence", "Aspect Radar", "Customer Support", "Billing Crisis",
    "Glowing Product", "Product Praise", "Latency Report", "Sarcastic Review",
    "Enterprise Plan", "Starter Plan", "Professional Plan", "Mobile App",
    "Black Friday", "Monday Morning", "Tuesday Morning", "United States",
    "Push Notifications", "Offline Mode", "Json Lines", "Dark Mode",
}


def extract_entities(text: str) -> dict:
    raw = text or ""
    companies: list[str] = []
    products: list[str] = []
    people: list[str] = []
    locations: list[str] = []

    for company in _KNOWN_COMPANIES:
        if re.search(rf"\b{re.escape(company)}\b", raw, re.I):
            companies.append(company)

    for match in _PRODUCT_PATTERN.finditer(raw):
        label = match.group(1).strip()
        if label not in products:
            products.append(label)

    for loc in _KNOWN_LOCATIONS:
        if re.search(rf"\b{re.escape(loc)}\b", raw, re.I):
            locations.append(loc)

    skip_set = set(companies) | set(products) | set(locations) | _NON_PERSON_MULTI_TOKENS
    for match in _TITLED_PERSON_RE.finditer(raw):
        name = match.group(1).strip()
        if name not in skip_set and name not in people:
            people.append(name)

    for match in _MULTIWORD_PERSON_RE.finditer(raw):
        name = match.group(1).strip()
        if name in skip_set or name.lower() in {s.lower() for s in skip_set}:
            continue
        first_word = name.split()[0]
        if first_word in {"The", "This", "That", "When", "What", "How", "Why", "After", "Before", "No", "Zero", "Just", "Right", "Oh", "Yeah"}:
            continue
        if name not in people:
            people.append(name)

    mentions = list(dict.fromkeys(f"@{m}" for m in _MENTION_RE.findall(raw)))
    hashtags = list(dict.fromkeys(f"#{h}" for h in _HASHTAG_RE.findall(raw)))
    cashtags = list(dict.fromkeys(f"${c}" for c in _CASHTAG_RE.findall(raw)))

    return {
        "companies": companies[:8],
        "products": products[:8],
        "people": people[:8],
        "locations": locations[:8],
        "mentions": mentions[:8],
        "hashtags": hashtags[:8],
        "cashtags": cashtags[:8],
    }
