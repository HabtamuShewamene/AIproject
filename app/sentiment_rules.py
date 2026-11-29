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
    r"how (?:impressive|thoughtful|convenient|helpful|shocking)\s*[—:-]",
    r"how thoughtful\b.{0,25}\b(deprecate|remove|delete|charge|captcha|lock|break|friday|weekend)",
    r"so thoughtful of them",
    r"masterpiece again",
    r"thanks for nothing",
    # --- Contrastive / scare-quote structural irony ---
    r"\bright,\s+['\"][^'\"]{3,50}['\"]",
    r"\boh (?:yes|clearly|sure|totally),?\s+(?:['\"]|[a-z]+ly\s)",
    r"\bjust love\b.{0,55}\b(clicks?|steps?|delay|slow|broken|crash|bug|wait|billing|fee|cost|charge)",
    r"\blove how .{0,55}\b(friday afternoon|holiday weekend|weekend|by design|\d+\s+(?:manual\s+)?(?:configuration\s+)?steps?|\d+\s+clicks?|\d+\s+confirmation\s+screens?)",
    r"\b(?:if|when)\s+['\"][^'\"]{2,25}['\"]\s+means\s+(?:crash|broken|wait|fail|delay|zero|nothing|\d+)",
    r"\bif\s+by\s+['\"]?\w+['\"]?\s+you\s+mean\b",
    r"\.\s*unless\s+you(?:'re| are)\s+(?:a\s+)?(?:developer|customer|user|trying|actually|paying)",
    r"\b(?:best|great)\s+time\s+to\s+(?:push|deploy|ship)\b.{0,40}\b(?:breaking|weekend|holiday|friday)",
    r"\benjoy finding nothing\b",
    r"\bpromptly shipped the exact opposite\b",
    r"\bon day \d+ and counting\b",
    r"\bchecks watch\b",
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


_CLAUSE_CONTRAST_RE = re.compile(
    r"\b(but|however|although|even though|yet|while|on the other hand|except)\b",
    re.IGNORECASE,
)

_EXTENDED_POS_RE = re.compile(
    r"\b(?:love|like|great|good|awesome|amazing|excellent|perfect|beautiful|fantastic|"
    r"smooth|fast|helpful|reliable|clean|responsive|impressive|solid|intuitive)\b",
    re.IGNORECASE,
)

_EXTENDED_NEG_RE = re.compile(
    r"\b(?:hate|terrible|awful|worst|stupid|annoying|disgusting|broken|crash(?:ed|es|ing)?|"
    r"useless|garbage|bad|horrible|slow|frustrated|disappointed|bug|bugs|error|errors|"
    r"expensive|overpriced|outage|lag|freeze|delayed|unusable|clunky|confusing)\b",
    re.IGNORECASE,
)


def detect_mixed_sentiment(
    text: str,
    probabilities: dict | None = None,
    aspects: list | None = None,
) -> dict:
    """Detect genuine dual-polarity ('Mixed') feedback via contrastive clauses, aspects, or probabilities."""
    raw = (text or "").strip()
    lower = raw.lower()
    empty = {
        "is_mixed": False,
        "contrast_marker": None,
        "positive_segments": [],
        "negative_segments": [],
        "label": None,
    }
    if not raw or contains_sarcasm(lower):
        return empty

    # 1. Clause-split contrast detection (e.g. "I like the idea, but the implementation is terrible.")
    parts = re.split(
        r"\b(?:but|however|although|even though|yet|on the other hand)\b|;",
        raw,
        flags=re.IGNORECASE,
    )
    pos_segments: list[str] = []
    neg_segments: list[str] = []
    contrast_match = _CLAUSE_CONTRAST_RE.search(raw)

    if len(parts) >= 2:
        for seg in parts:
            seg_clean = seg.strip(" ,.!?:;-")
            if not seg_clean:
                continue
            pos_hits = len(_EXTENDED_POS_RE.findall(seg_clean))
            neg_hits = len(_EXTENDED_NEG_RE.findall(seg_clean))
            if pos_hits > neg_hits and not has_negated_positive(seg_clean):
                pos_segments.append(seg_clean[:120])
            elif neg_hits > pos_hits or has_negated_positive(seg_clean):
                neg_segments.append(seg_clean[:120])

    if pos_segments and neg_segments:
        return {
            "is_mixed": True,
            "contrast_marker": contrast_match.group(1).lower() if contrast_match else "clause_contrast",
            "positive_segments": pos_segments[:2],
            "negative_segments": neg_segments[:2],
            "label": "mixed",
        }

    # 2. Aspect polarity conflict (one aspect clearly positive, another clearly negative)
    if aspects:
        pos_aspects = [a.get("label", "") for a in aspects if a.get("polarity") == "positive"]
        neg_aspects = [a.get("label", "") for a in aspects if a.get("polarity") == "negative"]
        if pos_aspects and neg_aspects:
            return {
                "is_mixed": True,
                "contrast_marker": "aspect_conflict",
                "positive_segments": pos_aspects[:2],
                "negative_segments": neg_aspects[:2],
                "label": "mixed",
            }

    # 3. Dual neural activation without contrast (model splits mass strongly between positive & negative)
    if probabilities and contrast_match:
        p_pos = float(probabilities.get("positive", 0.0))
        p_neg = float(probabilities.get("negative", 0.0))
        if p_pos >= 0.22 and p_neg >= 0.22 and abs(p_pos - p_neg) <= 0.40:
            return {
                "is_mixed": True,
                "contrast_marker": contrast_match.group(1).lower(),
                "positive_segments": [],
                "negative_segments": [],
                "label": "mixed",
            }

    return empty
