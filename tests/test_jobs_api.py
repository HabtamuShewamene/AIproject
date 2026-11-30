"""Tests for Phase 11 Async Background Jobs API (/api/v1/jobs/*)."""

import time
from fastapi.testclient import TestClient
import pytest

from app.main import app


client = TestClient(app)


@pytest.fixture
def isolated_jobs_db(tmp_path, monkeypatch):
    db_file = tmp_path / "jobs_test.db"
    monkeypatch.setenv("SENTIAI_DB_PATH", str(db_file))
    return db_file


def test_async_batch_job_lifecycle_and_persistence(isolated_jobs_db):
    texts = [
        "Fast, clean dashboard and helpful customer team!",
        "Double charged $199 and canceling subscription immediately!",
        "API webhook specification updates every Friday.",
    ] * 4  # 12 items

    r_create = client.post("/api/v1/jobs/batch", json={"texts": texts})
    assert r_create.status_code == 202
    job_id = r_create.json()["job_id"]
    assert r_create.json()["total_items"] == 12

    final_payload = None
    for _ in range(80):
        r_poll = client.get(f"/api/v1/jobs/{job_id}")
        assert r_poll.status_code == 200
        body = r_poll.json()
        if body["status"] == "completed":
            final_payload = body
            break
        assert body["status"] != "failed", f"Async batch job failed: {body.get('error')}"
        time.sleep(0.1)

    assert final_payload is not None
    assert final_payload["progress"] == 100.0
    assert final_payload["processed_items"] == 12
    assert final_payload["analysis_id"]
    assert len(final_payload["result"]["predictions"]) == 12

    r_list = client.get("/api/v1/jobs")
    assert r_list.status_code == 200
    assert any(j["job_id"] == job_id for j in r_list.json()["items"])


def test_async_thread_job_validation_and_completion(isolated_jobs_db):
    r_bad = client.post("/api/v1/jobs/thread", json={"url": "https://example.com/bad"})
    assert r_bad.status_code == 400

    r_over = client.post("/api/v1/jobs/batch", json={"texts": ["hello"] * 501})
    assert r_over.status_code == 422

    r_create = client.post(
        "/api/v1/jobs/thread",
        json={"url": "https://x.com/techcorp/status/1827364591029384756", "max_replies": 6, "provider": "synthetic"},
    )
    assert r_create.status_code == 202
    job_id = r_create.json()["job_id"]

    final_payload = None
    for _ in range(80):
        r_poll = client.get(f"/api/v1/jobs/{job_id}")
        assert r_poll.status_code == 200
        body = r_poll.json()
        if body["status"] == "completed":
            final_payload = body
            break
        assert body["status"] != "failed", f"Async thread job failed: {body.get('error')}"
        time.sleep(0.1)

    assert final_payload is not None
    assert final_payload["analysis_id"]
    assert final_payload["result"]["public_opinion"]["total_analyzed_comments"] > 0
