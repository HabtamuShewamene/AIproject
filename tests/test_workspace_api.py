"""Tests for Phase 10 SQLite Workspace Persistence, Auth/RBAC, Topic Fallback & Safe Exports."""

from fastapi.testclient import TestClient
import pytest

from app.main import app


client = TestClient(app)


@pytest.fixture
def isolated_workspace_db(tmp_path, monkeypatch):
    db_file = tmp_path / "workspace_test.db"
    monkeypatch.setenv("SENTIAI_DB_PATH", str(db_file))
    monkeypatch.setenv("SENTIAI_AUTH_SECRET", "test-only-signing-secret-0123456789")
    return db_file


def test_workspace_registration_login_and_rbac_guard(isolated_workspace_db):
    # First registered account can bootstrap admin role
    r_admin = client.post(
        "/api/v1/workspace/auth/register",
        json={
            "email": "lead@xintel.io",
            "password": "StrongPassword!1",
            "full_name": "Workspace Lead",
            "role": "admin",
        },
    )
    assert r_admin.status_code == 201
    admin_body = r_admin.json()
    assert admin_body["user"]["role"] == "admin"
    admin_token = admin_body["token"]

    # Verify /auth/me validates Bearer token
    r_me = client.get("/api/v1/workspace/auth/me", headers={"Authorization": f"Bearer {admin_token}"})
    assert r_me.status_code == 200
    assert r_me.json()["email"] == "lead@xintel.io"

    # Second user cannot self-promote to admin
    r_escalate = client.post(
        "/api/v1/workspace/auth/register",
        json={
            "email": "attacker@xintel.io",
            "password": "StrongPassword!2",
            "full_name": "Standard User",
            "role": "admin",
        },
    )
    assert r_escalate.status_code == 403

    # Register standard 'user' role and login
    r_user = client.post(
        "/api/v1/workspace/auth/register",
        json={
            "email": "viewer@xintel.io",
            "password": "StrongPassword!3",
            "full_name": "ReadOnly User",
            "role": "user",
        },
    )
    assert r_user.status_code == 201

    r_login = client.post(
        "/api/v1/workspace/auth/login",
        json={"email": "viewer@xintel.io", "password": "StrongPassword!3"},
    )
    assert r_login.status_code == 200
    user_token = r_login.json()["token"]

    # Standard 'user' role cannot delete or resolve alerts
    r_del = client.delete(
        "/api/v1/workspace/history/anl_nonexistent",
        headers={"Authorization": f"Bearer {user_token}"},
    )
    assert r_del.status_code == 403


def test_prediction_persists_history_raises_alert_and_exports_csv_safely(isolated_workspace_db):
    # Submit formula-like text with Critical churn risk
    r_pred = client.post(
        "/api/v1/predict/explain",
        json={"text": "=cmd|'/C calc'!A0 I am canceling my subscription today because billing double charged me!"},
    )
    assert r_pred.status_code == 200
    pred_data = r_pred.json()
    analysis_id = pred_data.get("analysis_id")
    assert analysis_id

    # Verify summary & history list contain the record
    r_hist = client.get("/api/v1/workspace/history")
    assert r_hist.status_code == 200
    assert any(item["id"] == analysis_id for item in r_hist.json()["items"])

    # Verify Critical alert auto-created and resolvable
    r_alerts = client.get("/api/v1/workspace/alerts?status=open")
    assert r_alerts.status_code == 200
    matching_alerts = [a for a in r_alerts.json()["items"] if a["analysis_id"] == analysis_id]
    assert len(matching_alerts) == 1
    alert_id = matching_alerts[0]["id"]

    r_resolve = client.post(f"/api/v1/workspace/alerts/{alert_id}/resolve")
    assert r_resolve.status_code == 200
    assert r_resolve.json()["status"] == "resolved"

    # Verify formula-injection escaping on CSV export + JSON export
    r_csv = client.get(f"/api/v1/workspace/history/{analysis_id}/export?format=csv")
    assert r_csv.status_code == 200
    assert "text/csv" in r_csv.headers["content-type"]
    assert "'=cmd" in r_csv.text

    r_json = client.get(f"/api/v1/workspace/history/{analysis_id}/export?format=json")
    assert r_json.status_code == 200
    assert r_json.json()["id"] == analysis_id


def test_topic_monitoring_synthetic_fallback_and_persistence(isolated_workspace_db):
    r_topic = client.post(
        "/api/v1/social/topic",
        json={"query": "X Intelligence", "limit": 8, "provider": "synthetic"},
    )
    assert r_topic.status_code == 200
    body = r_topic.json()
    assert body["query"] == "X Intelligence"
    assert body["total_tweets"] == 8
    assert body["provenance"]["provider_name"] == "synthetic"
    assert body["provenance"]["is_live_data"] is False
    assert "clusters" in body["intelligence"]
    assert "trends" in body["intelligence"]
    assert "executive_summary" in body["intelligence"]
    assert body.get("analysis_id")

    # Verify thread export works cleanly too
    r_thread = client.post(
        "/api/v1/social/thread",
        json={"url": "https://x.com/techcorp/status/1827364591029384756", "max_replies": 6, "provider": "synthetic"},
    )
    assert r_thread.status_code == 200
    thread_id = r_thread.json().get("analysis_id")
    assert thread_id
    r_thread_csv = client.get(f"/api/v1/workspace/history/{thread_id}/export?format=csv")
    assert r_thread_csv.status_code == 200
    assert "thread_reply" in r_thread_csv.text


def test_email_verification_password_reset_profile_and_session_revocation(isolated_workspace_db, monkeypatch):
    monkeypatch.setenv("SENTIAI_DEV_AUTH_CODES", "1")
    r_reg = client.post(
        "/api/v1/workspace/auth/register",
        json={
            "email": "security@xintel.io",
            "password": "OldPassword!123",
            "full_name": "Security Lead",
            "role": "admin",
        },
    )
    assert r_reg.status_code == 201
    old_token = r_reg.json()["token"]
    headers = {"Authorization": f"Bearer {old_token}"}

    # Update profile name & preferences
    r_prof = client.patch(
        "/api/v1/workspace/auth/profile",
        headers=headers,
        json={"full_name": "Security Director", "preferences": {"theme": "dark", "digest": "daily"}},
    )
    assert r_prof.status_code == 200
    assert r_prof.json()["full_name"] == "Security Director"
    assert r_prof.json()["preferences"]["digest"] == "daily"

    # Active sessions list shows 1 active session
    r_ses = client.get("/api/v1/workspace/auth/sessions", headers=headers)
    assert r_ses.status_code == 200
    assert len(r_ses.json()["sessions"]) == 1
    assert r_ses.json()["sessions"][0]["active"] is True

    # Verify email flow
    r_vreq = client.post("/api/v1/workspace/auth/verify-email/request", json={"email": "security@xintel.io"})
    assert r_vreq.status_code == 200
    vcode = r_vreq.json()["dev_code"]
    r_vconf = client.post(
        "/api/v1/workspace/auth/verify-email/confirm",
        json={"email": "security@xintel.io", "code": vcode},
    )
    assert r_vconf.status_code == 200
    assert r_vconf.json()["verified"] is True
    assert client.get("/api/v1/workspace/auth/me", headers=headers).json()["email_verified"] is True

    # Password reset flow revokes existing active token immediately
    r_rreq = client.post("/api/v1/workspace/auth/password-reset/request", json={"email": "security@xintel.io"})
    assert r_rreq.status_code == 200
    rcode = r_rreq.json()["dev_code"]
    r_rconf = client.post(
        "/api/v1/workspace/auth/password-reset/confirm",
        json={"email": "security@xintel.io", "code": rcode, "new_password": "BrandNewPassword!9"},
    )
    assert r_rconf.status_code == 200
    assert client.get("/api/v1/workspace/auth/me", headers=headers).status_code == 401

    # New password works and logout revokes that new token cleanly
    r_login = client.post(
        "/api/v1/workspace/auth/login",
        json={"email": "security@xintel.io", "password": "BrandNewPassword!9"},
    )
    assert r_login.status_code == 200
    new_token = r_login.json()["token"]
    new_headers = {"Authorization": f"Bearer {new_token}"}
    assert client.post("/api/v1/workspace/auth/logout", headers=new_headers).status_code == 200
    assert client.get("/api/v1/workspace/auth/me", headers=new_headers).status_code == 401


def test_rate_limit_middleware_enforces_429_cleanly(monkeypatch):
    from app.middleware import clear_rate_limiter

    clear_rate_limiter()
    monkeypatch.setenv("RATE_LIMIT_PER_MINUTE", "3")
    try:
        for _ in range(3):
            r = client.get("/api/v1/workspace/summary")
            assert r.status_code == 200
            assert r.headers.get("X-RateLimit-Limit") == "3"

        r_blocked = client.get("/api/v1/workspace/summary")
        assert r_blocked.status_code == 429
        assert r_blocked.json()["error"] == "RateLimitExceeded"
        assert int(r_blocked.headers.get("Retry-After", 0)) >= 1
        assert r_blocked.headers.get("X-Content-Type-Options") == "nosniff"
    finally:
        clear_rate_limiter()
