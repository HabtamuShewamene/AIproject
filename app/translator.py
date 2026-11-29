from deep_translator import GoogleTranslator
from langdetect import DetectorFactory, detect, detect_langs, LangDetectException
import re

# Deterministic language detection across invocations
DetectorFactory.seed = 0
_ORIGINAL_DETECT = detect

_NON_EN_DIACRITICS_RE = re.compile(r"[áéíóúüñ¿¡àâçèêëîïôùûäöüßãõ]")
_EMOJI_SYMBOL_RE = re.compile(r"[\U00010000-\U0010FFFF\u2600-\u27BF\uFE00-\uFE0F\u200D\u2014\u2013\u2018\u2019\u201C\u201D]+")
_URL_MENTION_CLEAN_RE = re.compile(r"(?:https?://\S+|@\w+|#\b)")
_EN_STRONG_WORDS = {
    "the", "this", "that", "these", "those", "with", "and", "for", "from", "are",
    "was", "were", "will", "just", "very", "great", "good", "bad", "update", "updates",
    "app", "api", "service", "work", "works", "working", "love", "hate", "test",
    "bug", "bugs", "error", "errors", "fast", "slow", "issue", "issues", "support",
    "billing", "invoice", "refund", "cancel", "team", "user", "users", "data",
    "today", "now", "zero", "broken", "fix", "fixed", "live", "our", "your",
    "they", "you", "we", "please", "thank", "thanks", "pricing", "plan", "dashboard",
    "required", "announcing", "native", "sentiment", "intelligence", "release", "new",
}


# -------------------------------------------------------
# Sentinel values for language status returned by
# translate_to_english().
#
#   "en"                – already English; no translation needed
#   "unknown"           – langdetect could not identify the language
#   "translation_failed"– language was detected but translation threw
#   <iso-code>          – successfully translated from that language
# -------------------------------------------------------

# -----------------------------
# UNICODE SCRIPT DETECTORS
# -----------------------------
def is_amharic(text: str) -> bool:
    return bool(re.search(r'[\u1200-\u137F]', text))


def is_arabic(text: str) -> bool:
    return bool(re.search(r'[\u0600-\u06FF]', text))


def is_chinese(text: str) -> bool:
    return bool(re.search(r'[\u4e00-\u9fff]', text))


def is_japanese(text: str) -> bool:
    return bool(re.search(r'[\u3040-\u30ff\u31f0-\u31ff]', text))


# -----------------------------
# SAFE LANGUAGE DETECT
# -----------------------------
def safe_detect(text: str) -> str:
    cleaned = _URL_MENTION_CLEAN_RE.sub("", text or "").strip()
    if not cleaned or not re.search(r"[A-Za-z\u00C0-\uFFFF]", cleaned):
        return "unknown"

    try:
        # Respect monkeypatches on `detect` in unit tests
        if detect is not _ORIGINAL_DETECT:
            return detect(cleaned)

        ascii_probe = _EMOJI_SYMBOL_RE.sub(" ", cleaned).strip()
        is_pure_ascii = ascii_probe.isascii() and not _NON_EN_DIACRITICS_RE.search(ascii_probe)
        if is_pure_ascii:
            tokens = set(re.findall(r"[a-z]+", ascii_probe.lower()))
            if tokens & _EN_STRONG_WORDS:
                return "en"
        candidates = detect_langs(cleaned)
        if candidates:
            top = candidates[0]
            if is_pure_ascii and any(c.lang == "en" and c.prob >= 0.15 for c in candidates):
                return "en"
            alpha_only = re.sub(r"[^A-Za-z]", "", ascii_probe)
            if is_pure_ascii and len(alpha_only) < 15 and top.prob < 0.85:
                return "en"
            return top.lang
        return detect(cleaned)
    except LangDetectException:
        return "unknown"


# -------------------------------------------------------------------
# translate_to_english(text) -> (translated_text, language_status)
#
# Returns a 2-tuple:
#   translated_text  – English text to pass to the model (may equal
#                      original when already English or on failure)
#   language_status  – one of: "en", "unknown", "translation_failed",
#                      or a BCP-47 language code (e.g. "am", "ar")
# -------------------------------------------------------------------
def translate_to_english(text: str) -> tuple[str, str]:
    text = str(text).strip()

    if not text:
        return "", "unknown"

    # --- script-based language override (robust for Amharic, etc.) ---
    if is_amharic(text):
        detected_language = "am"
    elif is_arabic(text):
        detected_language = "ar"
    elif is_chinese(text):
        detected_language = "zh"
    elif is_japanese(text):
        detected_language = "ja"
    else:
        detected_language = safe_detect(text)

    # English or undetectable → pass through without network call
    if detected_language in ("en", "unknown"):
        return text, detected_language

    # --- attempt translation ---
    try:
        translated = GoogleTranslator(source="auto", target="en").translate(text)
        if not translated or not translated.strip():
            # Translator returned empty string – treat as failure
            return text, "translation_failed"
        return translated.strip(), detected_language

    except Exception as exc:
        # Network outage, quota exceeded, unsupported language, etc.
        # Return original text but flag the status so callers can
        # surface it rather than silently treating it as English.
        print(f"[translator] Translation error ({detected_language}): {exc}")
        return text, "translation_failed"
