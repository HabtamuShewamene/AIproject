"""Enterprise unit and integration tests for Phase 10 intelligence upgrades."""

from app.conversation_service import analyze_conversation_thread
from app.copilot_service import generate_copilot_assistance
from app.emotion_detector import detect_emotion
from app.entity_extractor import extract_entities
from app.topic_clustering import cluster_topics
from app.triage_service import extract_aspects, evaluate_business_triage


def test_entity_extractor_social_tokens_and_no_common_word_people_false_positives():
    text = (
        "Authentication failed on @XIntelligence API using $MSFT Azure and #OpenAI SDK "
        "after Agent Sarah Chen tested Stripe billing in San Francisco."
    )
    entities = extract_entities(text)

    assert "Authentication" not in entities["people"]
    assert "Sarah Chen" in entities["people"] or "Sarah" in entities["people"]
    assert "@XIntelligence" in entities["mentions"]
    assert "#OpenAI" in entities["hashtags"]
    assert "$MSFT" in entities["cashtags"]
    assert "Stripe" in entities["companies"]
    assert "San Francisco" in entities["locations"]


def test_emotion_detector_suppresses_joy_on_sarcasm():
    text = "Oh wow, another 4-hour delay! Just love waiting with zero updates!"
    emotion = detect_emotion(text, sentiment="negative")

    assert emotion["primary"] in {"Frustration", "Anger", "Disappointment"}
    assert emotion["scores"]["Joy"] == 0.0
    assert sum(emotion["distribution"].values()) > 0.98


def test_topic_clustering_enterprise_taxonomy_and_sentiment_split():
    items = [
        {"text": "Double charged $99 on invoice and billing support ignored ticket", "sentiment": "negative"},
        {"text": "Pricing calculator shows wrong subscription tier", "sentiment": "negative"},
        {"text": "API returns HTTP 500 timeout during export job", "sentiment": "negative"},
        {"text": "New dark mode dashboard UX is super fast and clean!", "sentiment": "positive"},
    ]
    res = cluster_topics(items, query="x-intel")
    names = {c["name"]: c for c in res["clusters"]}

    assert "Billing & Pricing" in names
    assert names["Billing & Pricing"]["sentiment_split"]["negative"] == 100.0
    assert "Reliability & Bugs" in names or "Performance & Latency" in names


def test_aspect_extraction_handles_negation_and_clause_polarity():
    text = "Clean visual design, however API response was not fast and export crashed twice."
    aspects = extract_aspects(text, base_sentiment="negative", confidence=0.80)
    by_id = {a["aspect_id"]: a for a in aspects}

    assert by_id["performance_ux"]["polarity"] == "negative"


def test_copilot_quotes_specifics_and_sla():
    text = "Double billed $499 after HTTP 500 timeout and waiting 48 hours for billing support."
    aspects = extract_aspects(text, "negative", 0.92)
    triage = evaluate_business_triage(text, "negative", 0.92)
    copilot = generate_copilot_assistance(text, "negative", 0.92, triage, aspects)

    assert "$499" in copilot["extracted_specifics"]
    assert "sla_target" in copilot
    assert "Dear customer" in copilot["drafts"]["empathetic"]
    assert "$499" in copilot["drafts"]["empathetic"] or "499" in copilot["drafts"]["executive_brief"]


def test_conversation_thread_includes_emotions_mixed_and_cluster_recs():
    report = analyze_conversation_thread(
        url="https://x.com/techcorp/status/1827364591029384756",
        max_replies=10,
        provider_name="synthetic",
    )
    assert report["status"] == "ok"
    data = report["data"]

    assert "mixed_percentage" in data["public_opinion"]["distribution"]
    assert "emotion_distribution" in data["public_opinion"]
    assert all("emotion" in rep and "is_mixed" in rep for rep in data["replies"])
    assert len(data["executive_recommendations"]) >= 1
    assert data["topic_intelligence"]["top_complaints"]
