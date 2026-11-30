"""Versioned Async Jobs Router under /api/v1/jobs (Large Batches <= 500 & Large X Threads)."""

from __future__ import annotations

from typing import List, Optional
from fastapi import APIRouter, Header, HTTPException, Query, status
from pydantic import BaseModel, Field

import app.twitter_client as twitter_client
from app.jobs_service import get_job_status, list_jobs, submit_batch_job, submit_thread_job
from app.storage_service import resolve_bearer_user

router = APIRouter(prefix="/api/v1/jobs", tags=["Async Jobs v1"])


class AsyncBatchJobRequest(BaseModel):
    texts: List[str] = Field(..., min_length=1, max_length=500, description="Up to 500 feedback texts for async ingestion")


class AsyncThreadJobRequest(BaseModel):
    url: str = Field(..., description="Public Twitter/X post URL")
    max_replies: int = Field(default=100, ge=1, le=500)
    include_nested: bool = Field(default=True)
    provider: Optional[str] = Field(default=None)


@router.post("/batch", status_code=status.HTTP_202_ACCEPTED)
def create_batch_job(
    data: AsyncBatchJobRequest,
    authorization: Optional[str] = Header(default=None),
):
    user = resolve_bearer_user(authorization)
    return submit_batch_job(data.texts, user_id=user["sub"] if user else None)


@router.post("/thread", status_code=status.HTTP_202_ACCEPTED)
def create_thread_job(
    data: AsyncThreadJobRequest,
    authorization: Optional[str] = Header(default=None),
):
    if not twitter_client.is_valid_tweet_url(data.url):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="URL must be a valid Twitter/X post link (e.g., https://x.com/user/status/1234567890).",
        )
    user = resolve_bearer_user(authorization)
    return submit_thread_job(
        url=data.url,
        max_replies=data.max_replies,
        include_nested=data.include_nested,
        provider=data.provider,
        user_id=user["sub"] if user else None,
    )


@router.get("")
def get_recent_jobs(
    limit: int = Query(default=20, ge=1, le=100),
    authorization: Optional[str] = Header(default=None),
):
    user = resolve_bearer_user(authorization)
    items = list_jobs(limit=limit, user_id=user["sub"] if user else None)
    return {"total": len(items), "items": items}


@router.get("/{job_id}")
def get_single_job(job_id: str):
    job = get_job_status(job_id)
    if not job:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found.")
    return job
