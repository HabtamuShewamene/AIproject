"""SQLite-backed asynchronous background jobs service for large batches (<= 500) and X threads."""

from __future__ import annotations

import json
import threading
import uuid
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from app.storage_service import _connect, _db_path, record_analysis

_JOBS_LOCK = threading.Lock()
_JOBS_INIT_DBS: set[str] = set()
_EXECUTOR = ThreadPoolExecutor(max_workers=2, thread_name_prefix="xintel_job")


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _jobs_conn():
    conn = _connect()
    path_key = str(_db_path().resolve())
    if path_key not in _JOBS_INIT_DBS:
        with _JOBS_LOCK:
            if path_key not in _JOBS_INIT_DBS:
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS jobs (
                        id TEXT PRIMARY KEY,
                        workspace_user_id TEXT,
                        job_type TEXT NOT NULL,
                        status TEXT NOT NULL DEFAULT 'queued',
                        total_items INTEGER NOT NULL DEFAULT 0,
                        processed_items INTEGER NOT NULL DEFAULT 0,
                        progress REAL NOT NULL DEFAULT 0.0,
                        analysis_id TEXT,
                        result_json TEXT,
                        error TEXT,
                        created_at TEXT NOT NULL,
                        completed_at TEXT
                    )
                    """
                )
                conn.execute("CREATE INDEX IF NOT EXISTS idx_jobs_created ON jobs (created_at DESC)")
                conn.commit()
                _JOBS_INIT_DBS.add(path_key)
    return conn


def _run_batch_worker(job_id: str, texts: List[str], user_id: Optional[str]) -> None:
    from app.main import enhanced_sentiment_analysis

    total = len(texts)
    with _jobs_conn() as conn:
        conn.execute("UPDATE jobs SET status = 'running' WHERE id = ?", (job_id,))
        conn.commit()

    predictions: List[Dict[str, Any]] = []
    try:
        for idx, text in enumerate(texts, start=1):
            predictions.append(enhanced_sentiment_analysis(text))
            if idx % 10 == 0 or idx == total:
                pct = round((idx / max(total, 1)) * 100.0, 2)
                with _jobs_conn() as conn:
                    conn.execute(
                        "UPDATE jobs SET processed_items = ?, progress = ? WHERE id = ?",
                        (idx, pct, job_id),
                    )
                    conn.commit()

        counts = Counter(p["sentiment"] for p in predictions)
        summary = {
            sent: round((counts[sent] / max(total, 1)) * 100, 2)
            for sent in ["positive", "neutral", "negative", "uncertain"]
            if counts[sent] > 0
        }
        payload: Dict[str, Any] = {
            "total": total,
            "predictions": predictions,
            "summary": summary,
            "job_id": job_id,
        }
        analysis_id = record_analysis("batch", f"Async Batch ({total} items)", payload, user_id=user_id)
        payload["analysis_id"] = analysis_id
        with _jobs_conn() as conn:
            conn.execute(
                """
                UPDATE jobs
                SET status = 'completed', processed_items = ?, progress = 100.0,
                    analysis_id = ?, result_json = ?, completed_at = ?
                WHERE id = ?
                """,
                (total, analysis_id, json.dumps(payload, default=str), _utc_now(), job_id),
            )
            conn.commit()
    except Exception as exc:
        with _jobs_conn() as conn:
            conn.execute(
                "UPDATE jobs SET status = 'failed', error = ?, completed_at = ? WHERE id = ?",
                (str(exc), _utc_now(), job_id),
            )
            conn.commit()


def _run_thread_worker(
    job_id: str,
    url: str,
    max_replies: int,
    include_nested: bool,
    provider: Optional[str],
    user_id: Optional[str],
) -> None:
    from app.conversation_service import analyze_conversation_thread

    with _jobs_conn() as conn:
        conn.execute("UPDATE jobs SET status = 'running', progress = 15.0 WHERE id = ?", (job_id,))
        conn.commit()

    try:
        res = analyze_conversation_thread(
            url=url,
            max_replies=max_replies,
            include_nested=include_nested,
            provider_name=provider,
        )
        if res.get("status") == "error" or not res.get("data"):
            raise RuntimeError(res.get("error") or "Conversation retrieval failed")

        data = res["data"]
        analyzed_count = int((data.get("public_opinion") or {}).get("total_analyzed_comments") or 0)
        analysis_id = record_analysis("thread", url, data, user_id=user_id)
        data["analysis_id"] = analysis_id

        with _jobs_conn() as conn:
            conn.execute(
                """
                UPDATE jobs
                SET status = 'completed', total_items = ?, processed_items = ?, progress = 100.0,
                    analysis_id = ?, result_json = ?, completed_at = ?
                WHERE id = ?
                """,
                (
                    max(1, analyzed_count),
                    max(1, analyzed_count),
                    analysis_id,
                    json.dumps(data, default=str),
                    _utc_now(),
                    job_id,
                ),
            )
            conn.commit()
    except Exception as exc:
        with _jobs_conn() as conn:
            conn.execute(
                "UPDATE jobs SET status = 'failed', error = ?, completed_at = ? WHERE id = ?",
                (str(exc), _utc_now(), job_id),
            )
            conn.commit()


def submit_batch_job(texts: List[str], user_id: Optional[str] = None) -> Dict[str, Any]:
    job_id = f"job_{uuid.uuid4().hex[:12]}"
    created_at = _utc_now()
    total = len(texts)
    with _jobs_conn() as conn:
        conn.execute(
            """
            INSERT INTO jobs (id, workspace_user_id, job_type, status, total_items, processed_items, progress, created_at)
            VALUES (?, ?, 'batch', 'queued', ?, 0, 0.0, ?)
            """,
            (job_id, user_id, total, created_at),
        )
        conn.commit()
    _EXECUTOR.submit(_run_batch_worker, job_id, list(texts), user_id)
    return {
        "job_id": job_id,
        "job_type": "batch",
        "status": "queued",
        "total_items": total,
        "progress": 0.0,
        "created_at": created_at,
    }


def submit_thread_job(
    url: str,
    max_replies: int = 200,
    include_nested: bool = True,
    provider: Optional[str] = None,
    user_id: Optional[str] = None,
) -> Dict[str, Any]:
    job_id = f"job_{uuid.uuid4().hex[:12]}"
    created_at = _utc_now()
    with _jobs_conn() as conn:
        conn.execute(
            """
            INSERT INTO jobs (id, workspace_user_id, job_type, status, total_items, processed_items, progress, created_at)
            VALUES (?, ?, 'thread', 'queued', ?, 0, 0.0, ?)
            """,
            (job_id, user_id, max_replies, created_at),
        )
        conn.commit()
    _EXECUTOR.submit(_run_thread_worker, job_id, url, max_replies, include_nested, provider, user_id)
    return {
        "job_id": job_id,
        "job_type": "thread",
        "status": "queued",
        "total_items": max_replies,
        "progress": 0.0,
        "created_at": created_at,
    }


def get_job_status(job_id: str) -> Optional[Dict[str, Any]]:
    with _jobs_conn() as conn:
        row = conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
    if not row:
        return None
    return {
        "job_id": row["id"],
        "job_type": row["job_type"],
        "status": row["status"],
        "total_items": row["total_items"],
        "processed_items": row["processed_items"],
        "progress": row["progress"],
        "analysis_id": row["analysis_id"],
        "error": row["error"],
        "created_at": row["created_at"],
        "completed_at": row["completed_at"],
        "result": json.loads(row["result_json"]) if row["result_json"] else None,
    }


def list_jobs(limit: int = 20, user_id: Optional[str] = None) -> List[Dict[str, Any]]:
    with _jobs_conn() as conn:
        if user_id:
            rows = conn.execute(
                """
                SELECT id, job_type, status, total_items, processed_items, progress, analysis_id, error, created_at, completed_at
                FROM jobs WHERE workspace_user_id = ? OR workspace_user_id IS NULL
                ORDER BY created_at DESC LIMIT ?
                """,
                (user_id, max(1, min(limit, 100))),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT id, job_type, status, total_items, processed_items, progress, analysis_id, error, created_at, completed_at
                FROM jobs ORDER BY created_at DESC LIMIT ?
                """,
                (max(1, min(limit, 100)),),
            ).fetchall()
    return [
        {
            "job_id": r["id"],
            "job_type": r["job_type"],
            "status": r["status"],
            "total_items": r["total_items"],
            "processed_items": r["processed_items"],
            "progress": r["progress"],
            "analysis_id": r["analysis_id"],
            "error": r["error"],
            "created_at": r["created_at"],
            "completed_at": r["completed_at"],
        }
        for r in rows
    ]
