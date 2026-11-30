"""Versioned Workspace API Router (Phase 10 — Accounts, RBAC, Saved History, Triage Queue & Exports)."""

from __future__ import annotations

from typing import Any, Dict, Optional
from fastapi import APIRouter, Header, HTTPException, Query, Response, status
from pydantic import BaseModel, Field

from app.storage_service import (
    authenticate_user,
    confirm_email_verification,
    confirm_password_reset,
    delete_analysis,
    export_analysis_csv,
    get_analysis,
    get_user_profile,
    get_workspace_summary,
    list_alerts,
    list_analyses,
    list_user_sessions,
    register_user,
    request_email_verification,
    request_password_reset,
    resolve_alert,
    resolve_bearer_user,
    revoke_all_user_sessions,
    revoke_session,
    update_user_profile,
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


class ProfileUpdateRequest(BaseModel):
    full_name: Optional[str] = Field(default=None, min_length=2, max_length=80)
    preferences: Optional[Dict[str, Any]] = Field(default=None)


class EmailRequest(BaseModel):
    email: str = Field(..., min_length=5, max_length=120)


class VerifyConfirmRequest(BaseModel):
    email: str = Field(..., min_length=5, max_length=120)
    code: str = Field(..., min_length=4, max_length=12)


class PasswordResetConfirmRequest(BaseModel):
    email: str = Field(..., min_length=5, max_length=120)
    code: str = Field(..., min_length=4, max_length=12)
    new_password: str = Field(..., min_length=8, max_length=128)


@router.post("/auth/register", status_code=status.HTTP_201_CREATED)
def workspace_register(data: RegisterRequest, user_agent: Optional[str] = Header(default="web")):
    try:
        return register_user(data.email, data.password, data.full_name, requested_role=data.role, user_agent=user_agent or "web")
    except PermissionError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.post("/auth/login")
def workspace_login(data: LoginRequest, user_agent: Optional[str] = Header(default="web")):
    auth = authenticate_user(data.email, data.password, user_agent=user_agent or "web")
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
    profile = get_user_profile(claims["sub"])
    if not profile:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")
    return profile


@router.patch("/auth/profile")
def workspace_update_profile(data: ProfileUpdateRequest, authorization: Optional[str] = Header(default=None)):
    claims = resolve_bearer_user(authorization)
    if not claims:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Valid Bearer token is required.")
    try:
        updated = update_user_profile(claims["sub"], full_name=data.full_name, preferences=data.preferences)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    if not updated:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")
    return updated


@router.get("/auth/sessions")
def workspace_sessions(authorization: Optional[str] = Header(default=None)):
    claims = resolve_bearer_user(authorization)
    if not claims:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Valid Bearer token is required.")
    return {
        "current_session_id": claims.get("jti"),
        "sessions": list_user_sessions(claims["sub"]),
    }


@router.post("/auth/logout")
def workspace_logout(authorization: Optional[str] = Header(default=None)):
    claims = resolve_bearer_user(authorization)
    if not claims:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Valid Bearer token is required.")
    jti = claims.get("jti")
    if jti:
        revoke_session(jti, user_id=claims["sub"])
    return {"logged_out": True, "session_id": jti}


@router.post("/auth/logout-all")
def workspace_logout_all(authorization: Optional[str] = Header(default=None)):
    claims = resolve_bearer_user(authorization)
    if not claims:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Valid Bearer token is required.")
    count = revoke_all_user_sessions(claims["sub"])
    return {"revoked_sessions": count}


@router.post("/auth/verify-email/request")
def workspace_verify_email_request(data: EmailRequest):
    try:
        return request_email_verification(data.email)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.post("/auth/verify-email/confirm")
def workspace_verify_email_confirm(data: VerifyConfirmRequest):
    ok = confirm_email_verification(data.email, data.code)
    if not ok:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid or expired verification code.")
    return {"verified": True}


@router.post("/auth/password-reset/request")
def workspace_password_reset_request(data: EmailRequest):
    return request_password_reset(data.email)


@router.post("/auth/password-reset/confirm")
def workspace_password_reset_confirm(data: PasswordResetConfirmRequest):
    try:
        ok = confirm_password_reset(data.email, data.code, data.new_password)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    if not ok:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid or expired password reset code.")
    return {"password_reset": True}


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
