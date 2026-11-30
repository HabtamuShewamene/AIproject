"""Standalone SQLite workspace persistence, RBAC auth tokens, history, alerts, and safe exports."""

from __future__ import annotations

import base64
import csv
import hashlib
import hmac
import io
import json
import os
import re
import secrets
import sqlite3
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

_BASE_DIR = Path(__file__).resolve().parent.parent
_DEFAULT_DB_PATH = _BASE_DIR / "data" / "x_intelligence.db"
_PROCESS_FALLBACK_SECRET = secrets.token_bytes(32)
_DB_LOCK = threading.Lock()
_INITIALIZED_DBS: set[str] = set()

_EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")
_CSV_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")
_ALLOWED_SELF_ROLES = {"user", "analyst"}


def _db_path() -> Path:
    custom = os.getenv("SENTIAI_DB_PATH", "").strip()
    return Path(custom) if custom else _DEFAULT_DB_PATH


def _auth_secret() -> bytes:
    env_secret = os.getenv("SENTIAI_AUTH_SECRET", "").strip()
    if env_secret:
        return env_secret.encode("utf-8")
    return _PROCESS_FALLBACK_SECRET


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _connect() -> sqlite3.Connection:
    path = _db_path()
    path_key = str(path.resolve())
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), timeout=10.0, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    if path_key not in _INITIALIZED_DBS:
        with _DB_LOCK:
            if path_key not in _INITIALIZED_DBS:
                conn.execute("PRAGMA journal_mode=WAL;")
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS users (
                        id TEXT PRIMARY KEY,
                        email TEXT UNIQUE NOT NULL,
                        full_name TEXT NOT NULL,
                        role TEXT NOT NULL DEFAULT 'analyst',
                        password_hash TEXT NOT NULL,
                        email_verified INTEGER NOT NULL DEFAULT 0,
                        preferences_json TEXT NOT NULL DEFAULT '{}',
                        verify_code_hash TEXT,
                        verify_code_exp INTEGER,
                        reset_code_hash TEXT,
                        reset_code_exp INTEGER,
                        created_at TEXT NOT NULL
                    )
                    """
                )
                # Safe idempotent migration for pre-existing DB files
                existing_cols = {
                    r["name"] for r in conn.execute("PRAGMA table_info(users)").fetchall()
                }
                for col_name, col_def in [
                    ("email_verified", "INTEGER NOT NULL DEFAULT 0"),
                    ("preferences_json", "TEXT NOT NULL DEFAULT '{}'"),
                    ("verify_code_hash", "TEXT"),
                    ("verify_code_exp", "INTEGER"),
                    ("reset_code_hash", "TEXT"),
                    ("reset_code_exp", "INTEGER"),
                ]:
                    if col_name not in existing_cols:
                        conn.execute(f"ALTER TABLE users ADD COLUMN {col_name} {col_def}")
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS sessions (
                        id TEXT PRIMARY KEY,
                        user_id TEXT NOT NULL,
                        user_agent TEXT,
                        revoked INTEGER NOT NULL DEFAULT 0,
                        expires_at INTEGER NOT NULL,
                        created_at TEXT NOT NULL
                    )
                    """
                )
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS analyses (
                        id TEXT PRIMARY KEY,
                        workspace_user_id TEXT,
                        analysis_type TEXT NOT NULL,
                        source_label TEXT NOT NULL,
                        sentiment TEXT NOT NULL,
                        sentiment_detail TEXT,
                        is_mixed INTEGER NOT NULL DEFAULT 0,
                        confidence REAL NOT NULL DEFAULT 0.0,
                        urgency TEXT NOT NULL DEFAULT 'Standard',
                        churn_risk TEXT NOT NULL DEFAULT 'None',
                        language TEXT NOT NULL DEFAULT 'en',
                        payload_json TEXT NOT NULL,
                        created_at TEXT NOT NULL
                    )
                    """
                )
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS alerts (
                        id TEXT PRIMARY KEY,
                        analysis_id TEXT,
                        workspace_user_id TEXT,
                        severity TEXT NOT NULL,
                        urgency TEXT NOT NULL,
                        churn_risk TEXT NOT NULL,
                        intent TEXT NOT NULL,
                        summary_text TEXT NOT NULL,
                        status TEXT NOT NULL DEFAULT 'open',
                        resolved_by TEXT,
                        created_at TEXT NOT NULL,
                        resolved_at TEXT
                    )
                    """
                )
                conn.execute(
                    "CREATE INDEX IF NOT EXISTS idx_analyses_created ON analyses (created_at DESC)"
                )
                conn.execute(
                    "CREATE INDEX IF NOT EXISTS idx_alerts_status ON alerts (status, created_at DESC)"
                )
                conn.commit()
                _INITIALIZED_DBS.add(path_key)
    return conn


def _hash_password(password: str, salt: bytes | None = None) -> str:
    salt_bytes = salt or secrets.token_bytes(16)
    derived = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt_bytes,
        n=16384,
        r=8,
        p=1,
        dklen=32,
    )
    return f"scrypt${salt_bytes.hex()}${derived.hex()}"


def _verify_password(password: str, stored_hash: str) -> bool:
    try:
        scheme, salt_hex, expected_hex = stored_hash.split("$", 2)
        if scheme != "scrypt":
            return False
        recomputed = _hash_password(password, bytes.fromhex(salt_hex)).split("$", 2)[2]
        return hmac.compare_digest(recomputed, expected_hex)
    except Exception:
        return False


def _issue_token(user: Dict[str, Any], ttl_seconds: int = 86400, user_agent: str = "web") -> str:
    now_ts = int(datetime.now(timezone.utc).timestamp())
    expires_at = now_ts + ttl_seconds
    session_id = f"ses_{uuid.uuid4().hex[:12]}"
    created_at = _utc_now()
    with _connect() as conn:
        conn.execute(
            """
            INSERT INTO sessions (id, user_id, user_agent, revoked, expires_at, created_at)
            VALUES (?, ?, ?, 0, ?, ?)
            """,
            (session_id, user["id"], (user_agent or "web")[:120], expires_at, created_at),
        )
        conn.commit()
    claims = {
        "sub": user["id"],
        "jti": session_id,
        "email": user["email"],
        "full_name": user["full_name"],
        "role": user["role"],
        "iat": now_ts,
        "exp": expires_at,
    }
    payload_b64 = base64.urlsafe_b64encode(
        json.dumps(claims, separators=(",", ":")).encode("utf-8")
    ).decode("ascii").rstrip("=")
    sig = hmac.new(_auth_secret(), payload_b64.encode("ascii"), hashlib.sha256).digest()
    sig_b64 = base64.urlsafe_b64encode(sig).decode("ascii").rstrip("=")
    return f"{payload_b64}.{sig_b64}"


def verify_token(token: str) -> Optional[Dict[str, Any]]:
    if not token or "." not in token:
        return None
    try:
        payload_b64, sig_b64 = token.strip().split(".", 1)
        expected_sig = hmac.new(
            _auth_secret(), payload_b64.encode("ascii"), hashlib.sha256
        ).digest()
        expected_b64 = base64.urlsafe_b64encode(expected_sig).decode("ascii").rstrip("=")
        if not hmac.compare_digest(sig_b64, expected_b64):
            return None
        padded = payload_b64 + "=" * (-len(payload_b64) % 4)
        claims = json.loads(base64.urlsafe_b64decode(padded.encode("ascii")).decode("utf-8"))
        now_ts = int(datetime.now(timezone.utc).timestamp())
        if int(claims.get("exp", 0)) < now_ts:
            return None
        jti = claims.get("jti")
        if jti:
            with _connect() as conn:
                ses = conn.execute(
                    "SELECT revoked, expires_at FROM sessions WHERE id = ?",
                    (jti,),
                ).fetchone()
            if not ses or int(ses["revoked"]) != 0 or int(ses["expires_at"]) < now_ts:
                return None
        return claims
    except Exception:
        return None


def resolve_bearer_user(authorization: Optional[str]) -> Optional[Dict[str, Any]]:
    if not authorization or not authorization.lower().startswith("bearer "):
        return None
    return verify_token(authorization[7:].strip())


def _hash_one_time_code(code: str) -> str:
    return hmac.new(_auth_secret(), code.encode("utf-8"), hashlib.sha256).hexdigest()


def _send_auth_email(recipient: str, subject: str, body_text: str) -> bool:
    smtp_host = os.getenv("SMTP_HOST", "").strip()
    if not smtp_host:
        return False
    import smtplib
    from email.message import EmailMessage

    port = int(os.getenv("SMTP_PORT", "587"))
    sender = os.getenv("SMTP_FROM", "noreply@xintelligence.io")
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = sender
    msg["To"] = recipient
    msg.set_content(body_text)
    with smtplib.SMTP(smtp_host, port, timeout=10) as server:
        user = os.getenv("SMTP_USER", "").strip()
        pw = os.getenv("SMTP_PASSWORD", "").strip()
        if os.getenv("SMTP_STARTTLS", "1") == "1":
            server.starttls()
        if user and pw:
            server.login(user, pw)
        server.send_message(msg)
    return True


def _serialize_user_row(row: sqlite3.Row) -> Dict[str, Any]:
    try:
        prefs = json.loads(row["preferences_json"] or "{}")
    except Exception:
        prefs = {}
    return {
        "id": row["id"],
        "email": row["email"],
        "full_name": row["full_name"],
        "role": row["role"],
        "email_verified": bool(row["email_verified"]),
        "preferences": prefs,
        "created_at": row["created_at"],
    }


def register_user(
    email: str,
    password: str,
    full_name: str,
    requested_role: str = "analyst",
    user_agent: str = "web",
) -> Dict[str, Any]:
    clean_email = (email or "").strip().lower()
    if not _EMAIL_RE.match(clean_email):
        raise ValueError("Invalid email address format.")
    if not password or len(password) < 8:
        raise ValueError("Password must be at least 8 characters long.")
    clean_name = " ".join((full_name or "").split())[:80] or clean_email.split("@")[0]

    with _connect() as conn:
        existing = conn.execute("SELECT id FROM users WHERE email = ?", (clean_email,)).fetchone()
        if existing:
            raise ValueError("An account with this email already exists.")

        user_count_row = conn.execute("SELECT COUNT(*) AS cnt FROM users").fetchone()
        is_first_user = (user_count_row["cnt"] if user_count_row else 0) == 0

        role = (requested_role or "analyst").strip().lower()
        if role == "admin" and not is_first_user:
            raise PermissionError("Self-registration cannot claim admin role on an active workspace.")
        if role not in (_ALLOWED_SELF_ROLES | {"admin"}):
            raise ValueError("Role must be 'user', 'analyst', or 'admin' (bootstrap only).")

        user_id = f"usr_{uuid.uuid4().hex[:12]}"
        created_at = _utc_now()
        pw_hash = _hash_password(password)

        conn.execute(
            """
            INSERT INTO users (id, email, full_name, role, password_hash, email_verified, preferences_json, created_at)
            VALUES (?, ?, ?, ?, ?, 0, '{}', ?)
            """,
            (user_id, clean_email, clean_name, role, pw_hash, created_at),
        )
        conn.commit()

    user_dict = {
        "id": user_id,
        "email": clean_email,
        "full_name": clean_name,
        "role": role,
        "email_verified": False,
        "preferences": {},
        "created_at": created_at,
    }
    return {"user": user_dict, "token": _issue_token(user_dict, user_agent=user_agent)}


def authenticate_user(email: str, password: str, user_agent: str = "web") -> Optional[Dict[str, Any]]:
    clean_email = (email or "").strip().lower()
    if not clean_email or not password:
        return None
    with _connect() as conn:
        row = conn.execute(
            "SELECT id, email, full_name, role, password_hash, email_verified, preferences_json, created_at FROM users WHERE email = ?",
            (clean_email,),
        ).fetchone()
    if not row or not _verify_password(password, row["password_hash"]):
        return None
    user_dict = _serialize_user_row(row)
    return {"user": user_dict, "token": _issue_token(user_dict, user_agent=user_agent)}


def get_user_profile(user_id: str) -> Optional[Dict[str, Any]]:
    with _connect() as conn:
        row = conn.execute(
            "SELECT id, email, full_name, role, email_verified, preferences_json, created_at FROM users WHERE id = ?",
            (user_id,),
        ).fetchone()
    return _serialize_user_row(row) if row else None


def update_user_profile(
    user_id: str,
    full_name: Optional[str] = None,
    preferences: Optional[Dict[str, Any]] = None,
) -> Optional[Dict[str, Any]]:
    with _connect() as conn:
        row = conn.execute(
            "SELECT id, email, full_name, role, email_verified, preferences_json, created_at FROM users WHERE id = ?",
            (user_id,),
        ).fetchone()
        if not row:
            return None
        new_name = " ".join((full_name or "").split())[:80] if full_name is not None else row["full_name"]
        if not new_name:
            raise ValueError("Full name cannot be empty.")
        try:
            current_prefs = json.loads(row["preferences_json"] or "{}")
        except Exception:
            current_prefs = {}
        if preferences is not None:
            current_prefs.update(preferences)
        conn.execute(
            "UPDATE users SET full_name = ?, preferences_json = ? WHERE id = ?",
            (new_name, json.dumps(current_prefs), user_id),
        )
        conn.commit()
    return get_user_profile(user_id)


def list_user_sessions(user_id: str) -> List[Dict[str, Any]]:
    now_ts = int(datetime.now(timezone.utc).timestamp())
    with _connect() as conn:
        rows = conn.execute(
            """
            SELECT id, user_agent, revoked, expires_at, created_at
            FROM sessions
            WHERE user_id = ? AND expires_at >= ?
            ORDER BY created_at DESC
            LIMIT 25
            """,
            (user_id, now_ts),
        ).fetchall()
    return [
        {
            "session_id": r["id"],
            "user_agent": r["user_agent"] or "web",
            "active": int(r["revoked"]) == 0,
            "expires_at": r["expires_at"],
            "created_at": r["created_at"],
        }
        for r in rows
    ]


def revoke_session(session_id: str, user_id: Optional[str] = None) -> bool:
    with _connect() as conn:
        if user_id:
            cur = conn.execute("UPDATE sessions SET revoked = 1 WHERE id = ? AND user_id = ?", (session_id, user_id))
        else:
            cur = conn.execute("UPDATE sessions SET revoked = 1 WHERE id = ?", (session_id,))
        conn.commit()
        return cur.rowcount > 0


def revoke_all_user_sessions(user_id: str) -> int:
    with _connect() as conn:
        cur = conn.execute("UPDATE sessions SET revoked = 1 WHERE user_id = ?", (user_id,))
        conn.commit()
        return int(cur.rowcount)


def request_email_verification(email: str) -> Dict[str, Any]:
    clean_email = (email or "").strip().lower()
    code = f"{secrets.randbelow(900000) + 100000}"
    exp_ts = int(datetime.now(timezone.utc).timestamp()) + 900
    with _connect() as conn:
        row = conn.execute("SELECT id FROM users WHERE email = ?", (clean_email,)).fetchone()
        if not row:
            raise ValueError("Account not found.")
        conn.execute(
            "UPDATE users SET verify_code_hash = ?, verify_code_exp = ? WHERE id = ?",
            (_hash_one_time_code(code), exp_ts, row["id"]),
        )
        conn.commit()

    sent = _send_auth_email(
        clean_email,
        "Verify your X Intelligence email",
        f"Your 6-digit X Intelligence verification code is: {code} (expires in 15 minutes).",
    )
    res: Dict[str, Any] = {"status": "verification_sent", "delivery": "smtp" if sent else "dev_local"}
    if not sent and os.getenv("SENTIAI_DEV_AUTH_CODES", "1") == "1":
        res["dev_code"] = code
    return res


def confirm_email_verification(email: str, code: str) -> bool:
    clean_email = (email or "").strip().lower()
    clean_code = (code or "").strip()
    now_ts = int(datetime.now(timezone.utc).timestamp())
    with _connect() as conn:
        row = conn.execute(
            "SELECT id, verify_code_hash, verify_code_exp FROM users WHERE email = ?",
            (clean_email,),
        ).fetchone()
        if not row or not row["verify_code_hash"] or int(row["verify_code_exp"] or 0) < now_ts:
            return False
        if not hmac.compare_digest(row["verify_code_hash"], _hash_one_time_code(clean_code)):
            return False
        conn.execute(
            "UPDATE users SET email_verified = 1, verify_code_hash = NULL, verify_code_exp = NULL WHERE id = ?",
            (row["id"],),
        )
        conn.commit()
    return True


def request_password_reset(email: str) -> Dict[str, Any]:
    clean_email = (email or "").strip().lower()
    code = f"{secrets.randbelow(900000) + 100000}"
    exp_ts = int(datetime.now(timezone.utc).timestamp()) + 900
    found = False
    with _connect() as conn:
        row = conn.execute("SELECT id FROM users WHERE email = ?", (clean_email,)).fetchone()
        if row:
            found = True
            conn.execute(
                "UPDATE users SET reset_code_hash = ?, reset_code_exp = ? WHERE id = ?",
                (_hash_one_time_code(code), exp_ts, row["id"]),
            )
            conn.commit()

    sent = False
    if found:
        sent = _send_auth_email(
            clean_email,
            "Reset your X Intelligence password",
            f"Your 6-digit password reset code is: {code} (expires in 15 minutes).",
        )
    res: Dict[str, Any] = {
        "status": "If an account exists for that email, a reset code has been issued.",
        "delivery": "smtp" if sent else "dev_local",
    }
    if found and not sent and os.getenv("SENTIAI_DEV_AUTH_CODES", "1") == "1":
        res["dev_code"] = code
    return res


def confirm_password_reset(email: str, code: str, new_password: str) -> bool:
    clean_email = (email or "").strip().lower()
    clean_code = (code or "").strip()
    if not new_password or len(new_password) < 8:
        raise ValueError("New password must be at least 8 characters long.")
    now_ts = int(datetime.now(timezone.utc).timestamp())
    with _connect() as conn:
        row = conn.execute(
            "SELECT id, reset_code_hash, reset_code_exp FROM users WHERE email = ?",
            (clean_email,),
        ).fetchone()
        if not row or not row["reset_code_hash"] or int(row["reset_code_exp"] or 0) < now_ts:
            return False
        if not hmac.compare_digest(row["reset_code_hash"], _hash_one_time_code(clean_code)):
            return False
        conn.execute(
            "UPDATE users SET password_hash = ?, reset_code_hash = NULL, reset_code_exp = NULL WHERE id = ?",
            (_hash_password(new_password), row["id"]),
        )
        # Revoke active sessions immediately after credential reset
        conn.execute("UPDATE sessions SET revoked = 1 WHERE user_id = ?", (row["id"],))
        conn.commit()
    return True


def _extract_summary_fields(analysis_type: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    if analysis_type == "thread":
        root = payload.get("root_post") or {}
        opinion = payload.get("public_opinion") or {}
        dist = opinion.get("distribution") or {}
        neg_pct = float(dist.get("negative_percentage") or 0.0)
        pos_pct = float(dist.get("positive_percentage") or 0.0)
        sentiment = "negative" if neg_pct >= 45 else "positive" if pos_pct >= 55 else root.get("sentiment", "neutral")
        triage = root.get("triage") or {}
        urgency = "Critical" if neg_pct >= 50 else triage.get("urgency", "Standard")
        churn = "High" if neg_pct >= 50 else triage.get("churn_risk", "None")
        return {
            "sentiment": sentiment,
            "sentiment_detail": root.get("sentiment_detail", sentiment),
            "is_mixed": int(bool(root.get("is_mixed", False))),
            "confidence": float(root.get("confidence") or 0.0),
            "urgency": urgency,
            "churn_risk": churn,
            "language": "en",
            "intent": f"X Thread Stance ({opinion.get('overall_stance', 'Tracked')})",
            "summary_text": f"Thread ({opinion.get('total_analyzed_comments', 0)} replies): {neg_pct}% negative",
        }
    if analysis_type == "topic":
        summary = payload.get("summary") or {}
        pos = float(summary.get("positive") or 0.0)
        neg = float(summary.get("negative") or 0.0)
        sentiment = "negative" if neg >= 40 else "positive" if pos >= 55 else "neutral"
        urgency = "Critical" if neg >= 50 else "High" if neg >= 35 else "Standard"
        return {
            "sentiment": sentiment,
            "sentiment_detail": sentiment,
            "is_mixed": int(pos >= 25 and neg >= 25),
            "confidence": round(max(pos, neg, float(summary.get("neutral") or 0.0)) / 100.0, 4),
            "urgency": urgency,
            "churn_risk": "High" if neg >= 50 else "Medium" if neg >= 35 else "None",
            "language": "multi",
            "intent": f"Topic Monitor: {payload.get('query', '')}",
            "summary_text": f"Topic '{payload.get('query', '')}' across {payload.get('total_tweets', 0)} posts: {neg}% negative",
        }
    if analysis_type == "batch":
        preds = payload.get("predictions") or []
        summary = payload.get("summary") or {}
        neg = float(summary.get("negative") or 0.0)
        pos = float(summary.get("positive") or 0.0)
        crit_items = sum(1 for p in preds if (p.get("triage") or {}).get("urgency") in {"Critical", "High"})
        return {
            "sentiment": "negative" if neg >= 40 else "positive" if pos >= 55 else "neutral",
            "sentiment_detail": "mixed" if (pos >= 25 and neg >= 25) else ("negative" if neg >= 40 else "neutral"),
            "is_mixed": int(pos >= 25 and neg >= 25),
            "confidence": round(max(pos, neg, float(summary.get("neutral") or 0.0)) / 100.0, 4),
            "urgency": "Critical" if crit_items > 0 else "Standard",
            "churn_risk": "High" if crit_items > 0 else "None",
            "language": "multi",
            "intent": "Batch Ingestion",
            "summary_text": f"Batch ({payload.get('total', len(preds))} items): {crit_items} high/critical urgency row(s)",
        }

    # single / tweet default
    triage = payload.get("triage") or {}
    text_snippet = " ".join(str(payload.get("original_text") or payload.get("tweet_text") or payload.get("text") or "").split())[:100]
    return {
        "sentiment": payload.get("sentiment", "neutral"),
        "sentiment_detail": payload.get("sentiment_detail", payload.get("sentiment", "neutral")),
        "is_mixed": int(bool(payload.get("is_mixed", False))),
        "confidence": float(payload.get("confidence") or 0.0),
        "urgency": triage.get("urgency", "Standard"),
        "churn_risk": triage.get("churn_risk", "None"),
        "language": payload.get("language", "en"),
        "intent": triage.get("intent", "General Feedback"),
        "summary_text": f"[{triage.get('urgency', 'Standard')}] {text_snippet}",
    }


def record_analysis(
    analysis_type: str,
    source_label: str,
    payload: Dict[str, Any],
    user_id: Optional[str] = None,
) -> str:
    """Persist analysis payload to SQLite and automatically raise triage alerts for Critical/High risk."""
    analysis_id = f"anl_{uuid.uuid4().hex[:12]}"
    meta = _extract_summary_fields(analysis_type, payload)
    created_at = _utc_now()
    clean_label = " ".join(str(source_label or "").split())[:160] or analysis_type

    with _connect() as conn:
        conn.execute(
            """
            INSERT INTO analyses (
                id, workspace_user_id, analysis_type, source_label, sentiment,
                sentiment_detail, is_mixed, confidence, urgency, churn_risk,
                language, payload_json, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                analysis_id,
                user_id,
                analysis_type,
                clean_label,
                meta["sentiment"],
                meta["sentiment_detail"],
                meta["is_mixed"],
                meta["confidence"],
                meta["urgency"],
                meta["churn_risk"],
                meta["language"],
                json.dumps(payload, default=str),
                created_at,
            ),
        )

        if meta["urgency"] in {"Critical", "High"}:
            alert_id = f"alt_{uuid.uuid4().hex[:12]}"
            conn.execute(
                """
                INSERT INTO alerts (
                    id, analysis_id, workspace_user_id, severity, urgency,
                    churn_risk, intent, summary_text, status, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'open', ?)
                """,
                (
                    alert_id,
                    analysis_id,
                    user_id,
                    "critical" if meta["urgency"] == "Critical" else "warning",
                    meta["urgency"],
                    meta["churn_risk"],
                    meta["intent"],
                    meta["summary_text"],
                    created_at,
                ),
            )
        conn.commit()
    return analysis_id


def list_analyses(
    limit: int = 30,
    analysis_type: Optional[str] = None,
    sentiment: Optional[str] = None,
    user_id: Optional[str] = None,
) -> List[Dict[str, Any]]:
    clauses: List[str] = []
    params: List[Any] = []
    if analysis_type:
        clauses.append("analysis_type = ?")
        params.append(analysis_type)
    if sentiment:
        clauses.append("sentiment = ?")
        params.append(sentiment)
    if user_id:
        clauses.append("(workspace_user_id = ? OR workspace_user_id IS NULL)")
        params.append(user_id)

    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    params.append(max(1, min(limit, 200)))

    with _connect() as conn:
        rows = conn.execute(
            f"""
            SELECT id, workspace_user_id, analysis_type, source_label, sentiment,
                   sentiment_detail, is_mixed, confidence, urgency, churn_risk,
                   language, created_at
            FROM analyses
            {where_sql}
            ORDER BY created_at DESC
            LIMIT ?
            """,
            params,
        ).fetchall()

    return [
        {
            "id": r["id"],
            "workspace_user_id": r["workspace_user_id"],
            "analysis_type": r["analysis_type"],
            "source_label": r["source_label"],
            "sentiment": r["sentiment"],
            "sentiment_detail": r["sentiment_detail"],
            "is_mixed": bool(r["is_mixed"]),
            "confidence": r["confidence"],
            "urgency": r["urgency"],
            "churn_risk": r["churn_risk"],
            "language": r["language"],
            "created_at": r["created_at"],
        }
        for r in rows
    ]


def get_analysis(analysis_id: str) -> Optional[Dict[str, Any]]:
    with _connect() as conn:
        row = conn.execute(
            "SELECT * FROM analyses WHERE id = ?",
            (analysis_id,),
        ).fetchone()
    if not row:
        return None
    return {
        "id": row["id"],
        "workspace_user_id": row["workspace_user_id"],
        "analysis_type": row["analysis_type"],
        "source_label": row["source_label"],
        "sentiment": row["sentiment"],
        "sentiment_detail": row["sentiment_detail"],
        "is_mixed": bool(row["is_mixed"]),
        "confidence": row["confidence"],
        "urgency": row["urgency"],
        "churn_risk": row["churn_risk"],
        "language": row["language"],
        "created_at": row["created_at"],
        "payload": json.loads(row["payload_json"]),
    }


def delete_analysis(analysis_id: str) -> bool:
    with _connect() as conn:
        cur = conn.execute("DELETE FROM analyses WHERE id = ?", (analysis_id,))
        conn.execute("DELETE FROM alerts WHERE analysis_id = ?", (analysis_id,))
        conn.commit()
        return cur.rowcount > 0


def _csv_safe(value: Any) -> str:
    s = "" if value is None else str(value)
    if s and s[0] in _CSV_FORMULA_PREFIXES:
        return "'" + s
    return s


def export_analysis_csv(record: Dict[str, Any]) -> str:
    """Serialize any saved analysis (single, thread, topic, batch) as formula-safe CSV."""
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["record_id", "type", "item_ref", "author", "text", "sentiment", "sentiment_detail", "confidence", "urgency", "churn_risk"])

    payload = record.get("payload") or {}
    atype = record.get("analysis_type", "single")
    rid = record.get("id", "")

    if atype == "thread":
        root = payload.get("root_post") or {}
        writer.writerow([
            rid, "thread_root", root.get("post_id", ""), root.get("author", ""),
            _csv_safe(root.get("text", "")), root.get("sentiment", ""),
            root.get("sentiment_detail", ""), root.get("confidence", ""),
            (root.get("triage") or {}).get("urgency", ""), (root.get("triage") or {}).get("churn_risk", ""),
        ])
        for rep in payload.get("replies") or []:
            writer.writerow([
                rid, "thread_reply", rep.get("reply_id", ""), rep.get("author", ""),
                _csv_safe(rep.get("text", "")), rep.get("sentiment", ""),
                rep.get("sentiment_detail", ""), rep.get("confidence", ""),
                (rep.get("triage") or {}).get("urgency", ""), (rep.get("triage") or {}).get("churn_risk", ""),
            ])
    elif atype == "topic":
        for idx, item in enumerate(payload.get("results") or [], start=1):
            writer.writerow([
                rid, "topic_post", idx, item.get("author", ""),
                _csv_safe(item.get("text", "")), item.get("sentiment", ""),
                item.get("sentiment", ""), item.get("confidence", ""), "", "",
            ])
    elif atype == "batch":
        for idx, item in enumerate(payload.get("predictions") or [], start=1):
            triage = item.get("triage") or {}
            writer.writerow([
                rid, "batch_item", idx, "", _csv_safe(item.get("original_text", item.get("text", ""))),
                item.get("sentiment", ""), item.get("sentiment_detail", ""), item.get("confidence", ""),
                triage.get("urgency", ""), triage.get("churn_risk", ""),
            ])
    else:
        triage = payload.get("triage") or {}
        writer.writerow([
            rid, atype, rid, "", _csv_safe(payload.get("original_text", payload.get("text", ""))),
            payload.get("sentiment", ""), payload.get("sentiment_detail", ""), payload.get("confidence", ""),
            triage.get("urgency", ""), triage.get("churn_risk", ""),
        ])

    return output.getvalue()


def list_alerts(status_filter: Optional[str] = None, limit: int = 50) -> List[Dict[str, Any]]:
    clauses: List[str] = []
    params: List[Any] = []
    if status_filter in {"open", "resolved"}:
        clauses.append("status = ?")
        params.append(status_filter)
    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    params.append(max(1, min(limit, 200)))

    with _connect() as conn:
        rows = conn.execute(
            f"""
            SELECT id, analysis_id, workspace_user_id, severity, urgency, churn_risk,
                   intent, summary_text, status, resolved_by, created_at, resolved_at
            FROM alerts
            {where_sql}
            ORDER BY created_at DESC
            LIMIT ?
            """,
            params,
        ).fetchall()

    return [dict(r) for r in rows]


def resolve_alert(alert_id: str, resolved_by: str = "analyst") -> Optional[Dict[str, Any]]:
    resolved_at = _utc_now()
    with _connect() as conn:
        cur = conn.execute(
            """
            UPDATE alerts
            SET status = 'resolved', resolved_by = ?, resolved_at = ?
            WHERE id = ?
            """,
            (resolved_by, resolved_at, alert_id),
        )
        conn.commit()
        if cur.rowcount == 0:
            return None
        row = conn.execute("SELECT * FROM alerts WHERE id = ?", (alert_id,)).fetchone()
    return dict(row) if row else None


def get_workspace_summary() -> Dict[str, Any]:
    with _connect() as conn:
        total_analyses = conn.execute("SELECT COUNT(*) FROM analyses").fetchone()[0]
        open_alerts = conn.execute("SELECT COUNT(*) FROM alerts WHERE status = 'open'").fetchone()[0]
        by_type_rows = conn.execute(
            "SELECT analysis_type, COUNT(*) AS cnt FROM analyses GROUP BY analysis_type"
        ).fetchall()
        by_sent_rows = conn.execute(
            "SELECT sentiment, COUNT(*) AS cnt FROM analyses GROUP BY sentiment"
        ).fetchall()

    return {
        "total_analyses": int(total_analyses),
        "open_alerts": int(open_alerts),
        "by_type": {r["analysis_type"]: int(r["cnt"]) for r in by_type_rows},
        "by_sentiment": {r["sentiment"]: int(r["cnt"]) for r in by_sent_rows},
    }
