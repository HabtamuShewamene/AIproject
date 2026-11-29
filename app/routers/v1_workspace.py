"""Versioned Workspace API Router (Phase 10 — Accounts, RBAC, Saved History, Triage Queue & Exports)."""

from __future__ import annotations

from typing import Optional
from fastapi import APIRouter, Header, HTTPException, Query, Response, status
from pydantic import BaseModel, Field

from app.storage_service import (
    authenticate_user,
    delete_analysis,
    export_analysis_csv,
    get_analysis,
    get_workspace_summary,
    list_alerts,
    list_analyses,
    register_user,
    resolve_alert,
    resolve_bearer_user,
)

router = APIRouter(prefix="/api/v1/workspace", tags=["Enterprise Workspace v1"])


class RegisterRequest(BaseModel):
    email: str = Field(..., min_length=5, max_length=120)
    password: str = Field(..., min_length=8, max_length=128)
    full_name: str = Field(..., min_length=2, max_length=80)
    role: str = Field(default="analyst", description="Role: user, analyst, or admin (first workspace user only)")


class LoginRequest(BaseModel):
    email: str = Field(..., min_length=5, max_length=120)
    password: str = Field(..., min_length=1, max_length=128)


@router.post("/auth/register", status_code=status.HTTP_201_CREATED)
def workspace_register(data: RegisterRequest):
    try:
        return register_user(data.email, data.password, data.full_name, requested_role=data.role)
    except PermissionError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.post("/auth/login")
def workspace_login(data: LoginRequest):
    auth = authenticate_user(data.email, data.password)
    if not auth:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
        )
    return auth


@router.get("/auth/me")
def workspace_me(authorization: Optional[str] = Header(default=None)):
    claims = resolve_bearer_user(authorization)
    if not claims:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Valid Bearer token is required.",
        )
    return {
        "id": claims["sub"],
        "email": claims["email"],
        "full_name": claims["full_name"],
        "role": claims["role"],
    }


@router.get("/summary")
def workspace_summary():
    return get_workspace_summary()


@router.get("/history")
def workspace_history(
    limit: int = Query(default=30, ge=1, le=200),
    analysis_type: Optional[str] = Query(default=None),
    sentiment: Optional[str] = Query(default=None),
    authorization: Optional[str] = Header(default=None),
):
    claims = resolve_bearer_user(authorization)
    user_id = claims["sub"] if claims else None
    items = list_analyses(
        limit=limit,
        analysis_type=analysis_type,
        sentiment=sentiment,
        user_id=user_id,
    )
    return {"total": len(items), "items": items}


@router.get("/history/{analysis_id}")
def workspace_history_detail(analysis_id: str):
    record = get_analysis(analysis_id)
    if not record:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Analysis record not found.")
    return record


@router.get("/history/{analysis_id}/export")
def workspace_export_report(
    analysis_id: str,
    format: str = Query(default="csv", pattern="^(csv|json)$"),
):
    record = get_analysis(analysis_id)
    if not record:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Analysis record not found.")

    if format == "json":
        import json

        body = json.dumps(record, indent=2, default=str)
        return Response(
            content=body,
            media_type="application/json",
            headers={"Content-Disposition": f'attachment; filename="x_intelligence_{analysis_id}.json"'},
        )

    csv_body = export_analysis_csv(record)
    return Response(
        content=csv_body,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="x_intelligence_{analysis_id}.csv"'},
    )


@router.delete("/history/{analysis_id}")
def workspace_delete_record(
    analysis_id: str,
    authorization: Optional[str] = Header(default=None),
):
    claims = resolve_bearer_user(authorization)
    if claims and claims.get("role") == "user":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Role 'user' cannot delete saved intelligence reports; analyst or admin role required.",
        )
    deleted = delete_analysis(analysis_id)
    if not deleted:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Analysis record not found.")
    return {"deleted": True, "id": analysis_id}


@router.get("/alerts")
def workspace_alerts(
    status_filter: Optional[str] = Query(default=None, alias="status"),
    limit: int = Query(default=50, ge=1, le=200),
):
    items = list_alerts(status_filter=status_filter, limit=limit)
    return {"total": len(items), "items": items}


@router.post("/alerts/{alert_id}/resolve")
def workspace_resolve_alert(
    alert_id: str,
    authorization: Optional[str] = Header(default=None),
):
    claims = resolve_bearer_user(authorization)
    if claims and claims.get("role") == "user":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Analyst or admin role required to resolve triage alerts.",
        )
    resolver = claims["email"] if claims else "workspace_analyst"
    updated = resolve_alert(alert_id, resolved_by=resolver)
    if not updated:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Alert not found.")
    return updated
