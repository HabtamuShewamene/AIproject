"""Live deployment smoke-check CLI for X Intelligence backend & frontend.

Usage:
    python tools/smoke_check.py --api-url http://127.0.0.1:8000 --frontend-url http://127.0.0.1:3005
"""
from __future__ import annotations

import argparse
import json
import sys
from typing import Any
from urllib.error import URLError
from urllib.parse import urlparse
from urllib.request import ProxyHandler, Request, build_opener, urlopen


def _open_url(req: Request, *, timeout: float):
    host = (urlparse(req.full_url).hostname or "").lower()
    if host in {"127.0.0.1", "localhost", "::1"}:
        return build_opener(ProxyHandler({})).open(req, timeout=timeout)
    return urlopen(req, timeout=timeout)


def _http_json(
    url: str,
    *,
    method: str = "GET",
    payload: dict[str, Any] | None = None,
    timeout: float = 15.0,
) -> tuple[int, dict[str, Any]]:
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    headers = {"Accept": "application/json"}
    if data is not None:
        headers["Content-Type"] = "application/json"
    req = Request(url, data=data, headers=headers, method=method)
    with _open_url(req, timeout=timeout) as resp:
        raw = resp.read().decode("utf-8")
        return resp.status, json.loads(raw)


def _http_status(url: str, *, timeout: float = 10.0) -> tuple[int, str]:
    req = Request(url, method="GET")
    with _open_url(req, timeout=timeout) as resp:
        return resp.status, resp.read(2048).decode("utf-8", errors="ignore")


def run_smoke_checks(
    api_url: str,
    frontend_url: str | None = None,
    *,
    require_model: bool = True,
) -> dict[str, Any]:
    """Verify live backend probes, prediction API, workspace persistence, and optional UI."""
    base = api_url.rstrip("/")
    results: dict[str, Any] = {"api_url": base, "checks": {}}

    status, live = _http_json(f"{base}/health/live")
    assert status == 200 and live.get("status") == "alive", f"/health/live unexpected: {live}"
    results["checks"]["health_live"] = live

    status, ready = _http_json(f"{base}/health/ready")
    assert status == 200, f"/health/ready HTTP {status}"
    if require_model and not ready.get("model_loaded"):
        raise AssertionError(f"Expected loaded model on /health/ready, got: {ready}")
    results["checks"]["health_ready"] = ready

    status, openapi = _http_json(f"{base}/openapi.json")
    assert status == 200 and "/api/v1/predict/explain" in openapi.get("paths", {}), (
        "OpenAPI schema missing /api/v1/predict/explain"
    )
    results["checks"]["openapi_paths"] = len(openapi.get("paths", {}))

    status, pred = _http_json(
        f"{base}/api/v1/predict/explain",
        method="POST",
        payload={"text": "Fast, clean interface with zero friction and great reliability!"},
    )
    assert status == 200 and pred.get("sentiment") in {"positive", "neutral", "negative", "uncertain"}
    if require_model:
        assert pred.get("sentiment") == "positive", f"Expected positive smoke sentiment, got: {pred}"
    results["checks"]["predict_explain"] = {
        "sentiment": pred.get("sentiment"),
        "confidence": pred.get("confidence"),
    }

    status, summary = _http_json(f"{base}/api/v1/workspace/summary")
    assert status == 200 and "total_analyses" in summary
    results["checks"]["workspace_summary"] = {
        "total_analyses": summary.get("total_analyses"),
        "open_alerts": summary.get("open_alerts"),
    }

    if frontend_url:
        ui_base = frontend_url.rstrip("/")
        ui_status, snippet = _http_status(ui_base)
        assert ui_status == 200 and "X Intelligence" in snippet, (
            f"Frontend root {ui_base} did not serve expected shell (HTTP {ui_status})"
        )
        results["checks"]["frontend_root"] = {"url": ui_base, "status": ui_status}

    results["ok"] = True
    return results


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Smoke-test live X Intelligence deployment.")
    parser.add_argument("--api-url", default="http://127.0.0.1:8000", help="Backend base URL")
    parser.add_argument("--frontend-url", default="", help="Optional Next.js frontend base URL")
    parser.add_argument(
        "--allow-no-model",
        action="store_true",
        help="Allow running against a backend without loaded neural weights",
    )
    args = parser.parse_args(argv)
    try:
        report = run_smoke_checks(
            args.api_url,
            frontend_url=args.frontend_url or None,
            require_model=not args.allow_no_model,
        )
        print(json.dumps(report, indent=2))
        return 0
    except (AssertionError, URLError, OSError, json.JSONDecodeError) as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, indent=2), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
