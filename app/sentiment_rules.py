"""Shared sentiment heuristics used by main and intelligence modules."""

import re

NEGATIVE_WORDS = [
    "hate",
    "terrible",
    "awful",
    "worst",
    "stupid",
    "annoying",
    "disgusting",
    "broken",
    "crash",
    "crashed",
    "useless",
    "garbage",
    "bad",
    "horrible",
    "mad",
    "angry",
    "slow",
    "frustrated",
    "disappointed",
]

POSITIVE_WORDS = [
    "love",
    "great",
    "awesome",
    "amazing",
    "excellent",
    "perfect",
    "beautiful",
    "good",
    "fantastic",
]

SARCASM_PATTERNS = [
    # --- Core irony openers ---
    r"oh great",
    r"oh wow",
    r"oh sure",
    r"oh fantastic",
    r"oh really",
    r"yeah right",
    r"yeah totally",
    r"oh totally",
    r"oh clearly",
    # --- Positive-word + unambiguous negative-context combos ---
    r"just wonderful",
    r"just great",
    r"just perfect",
    r"just what we needed",
    r"wow amazing",
    r"fantastic, now",
    r"fantastic\. now",
    r"excellent, now",
    r"excellent\. now",
    r"great job breaking",
    r"very secure\.?$",
    # --- Sarcastic love/appreciation (require negative follow-on context) ---
    r"love that for me",
    r"love waiting\b(?!\?)",
    r"love how .{0,30}\b(never|always|still|keeps|broken|fail|slow|late|delay|bad|terrible|awful|annoying|useless|long|again|more|every time)\b",
    r"love it when .{0,30}\b(never|fail|broken|crash|slow|late|delay|always|bad|terrible|awful)\b",
    r"i (absolutely )?love waiting\b(?!\?)",
    r"absolutely love .{0,30}\b(never|fail|broken|slow|delay|bad)\b",
    # --- Delay / failure / irony patterns ---
    r"another .* delay",
    r"another .* outage",
    r"another .* meeting",
    r"another .* issue",
    r"another .* error",
    r"another breaking change",
    r"zero updates\b(?!\s+needed|\s+required)",
    # --- Context qualifiers that signal sarcasm ONLY with negative/complaint context ---
    r"(broken|slow|terrible|awful|horrible|useless|down|late|delay(?:ed)?|fail(?:ing|ed)?|buggy|crash(?:ing|ed)?|wait(?:ing)?|unhelpful|rude|missing|disappointing|ignoring|ignored)\b.{0,45}\b(as always|as per usual|as usual)",
    r"\b(as always|as per usual|as usual)\b.{0,45}\b(broken|slow|terrible|awful|horrible|useless|down|late|delay(?:ed)?|fail(?:ing|ed)?|buggy|crash(?:ing|ed)?|wait(?:ing)?|error)",
    r"(totally|perfectly) fine\b.{0,30}\b(wait|delay|bug|crash|broken|error|500|404|down|week|hour|lost|never|another|if you)",
    r"works perfectly\b.{0,25}\b(if|until|when|except|unless|never|not|crash|error|500)",
    r"works now and i have no idea why",
    r"what a surprise",
    r"big surprise",
    # --- Hyperbolic irony ---
    r"^amazing[.!]\s+.*(crash|broke|broken|fail|error|bug|down|wait|slow|delay|again|still|lost|stuck)",
    r"what a brilliant idea",
    r"perfect timing",
    r"nothing says",
    r"couldn't have gone worse",
    r"this is going so well",
    r"how lovely",
    r"how delightful",
    r"how exciting\s*[—-]",
    r"how thoughtful\b.{0,20}\b(deprecate|remove|delete|charge|captcha|lock|break)",
    r"masterpiece again",
    r"thanks for nothing",
]

NEGATION_WORDS = [
    "not",
    "never",
    "no",
    "don't",
    "didn't",
    "doesn't",
    "isn't",
    "wasn't",
    "aren't",
    "won't",
    "can't",
    "cannot",
]


def contains_sarcasm(text: str) -> bool:
    text = (text or "").lower()
    return any(re.search(pattern, text) for pattern in SARCASM_PATTERNS)


def sarcasm_score(text: str) -> int:
    """Return a light sarcasm score used for edge-case correction."""

    text = (text or "").lower()
    score = 0

    for pattern in SARCASM_PATTERNS:
        if re.search(pattern, text):
            score += 2

    positive_markers = count_keywords(text, POSITIVE_WORDS)
    negative_markers = count_keywords(text, NEGATIVE_WORDS)

    if positive_markers and negative_markers:
        score += 1

    if "..." in text or text.count("!") >= 2:
        score += 1

    if "yeah right" in text or "sure," in text or "as usual" in text:
        score += 1

    return score


def count_keywords(text: str, keywords: list) -> int:
    text = (text or "").lower()
    return sum(len(re.findall(rf"\b{re.escape(word)}\b", text)) for word in keywords)


def has_negation(text: str) -> bool:
    text = (text or "").lower()
    return any(re.search(rf"\b{re.escape(word)}\b", text) for word in NEGATION_WORDS)


DIRECT_NEGATED_POSITIVE_RE = re.compile(
    r"\b(?:not|never|don't|didn't|doesn't|isn't|wasn't|aren't|won't|can't|cannot)\s+"
    r"(?:\w+\s+)?(?:love|like|good|great|awesome|amazing|excellent|perfect|helpful|happy|worth|enjoy|recommend)\b"
)

POSITIVE_RELIEF_RE = re.compile(
    r"\b(?:not bad|no\s+(?:hidden|surprise|extra|unexpected)?\s*(?:fees?|charges?|bugs?|issues?|problems?|errors?|downtime|lag|delays?|hassle|complaints?|compromises?|pushback)|"
    r"never\s+(?:crashed|failed|had a better|disappointed|regretted)|zero\s+(?:bugs?|errors?|issues?|downtime|compromises?|friction|regrets?|hidden fees?))\b"
)


def has_negated_positive(text: str) -> bool:
    """Return True only when a positive sentiment term is directly negated (e.g., 'not love', 'not good')."""
    lower = (text or "").lower()
    if POSITIVE_RELIEF_RE.search(lower):
        return False
    return bool(DIRECT_NEGATED_POSITIVE_RE.search(lower))
