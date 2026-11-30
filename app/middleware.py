"""Enterprise middleware for correlation tracing, security headers, sliding-window rate limiting, and structured logs."""

from __future__ import annotations

import json
import logging
import os
import threading
import time
import uuid
from collections import defaultdict, deque
from typing import Callable

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

logger = logging.getLogger("sentiai.access")

_RATE_LOCK = threading.Lock()
_REQUEST_BUCKETS: dict[str, deque[float]] = defaultdict(deque)
_EXEMPT_PATHS = {"/", "/health/live", "/health/ready", "/openapi.json", "/docs", "/redoc"}


def clear_rate_limiter() -> None:
    """Reset sliding-window rate-limit state (useful in isolated test suites)."""
    with _RATE_LOCK:
        _REQUEST_BUCKETS.clear()


def _rate_limit_rpm() -> int:
    try:
        return int(os.getenv("RATE_LIMIT_PER_MINUTE", "240"))
    except ValueError:
        return 240


def _apply_security_headers(headers) -> None:
    headers["X-Content-Type-Options"] = "nosniff"
    headers["X-Frame-Options"] = "DENY"
    headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    headers["Cache-Control"] = "no-store"


class RequestTracingMiddleware(BaseHTTPMiddleware):
    """
    Middleware that enforces per-IP sliding-window API rate limits,
    guarantees an X-Request-ID header, injects HTTP security headers,
    measures latency, and emits structured JSON access logs.
    """

    async def dispatch(self, request: Request, call_next: Callable) -> Response:
        # Extract existing client correlation ID or generate a new UUIDv4
        request_id = request.headers.get("X-Request-ID") or str(uuid.uuid4())
        request.state.request_id = request_id
        client_ip = request.client.host if request.client else "unknown"
        limit = _rate_limit_rpm()
        remaining = limit

        if (
            limit > 0
            and request.method != "OPTIONS"
            and request.url.path not in _EXEMPT_PATHS
        ):
            now = time.monotonic()
            cutoff = now - 60.0
            with _RATE_LOCK:
                bucket = _REQUEST_BUCKETS[client_ip]
                while bucket and bucket[0] < cutoff:
                    bucket.popleft()
                if len(bucket) >= limit:
                    retry_after = max(1, int(60.0 - (now - bucket[0])) + 1)
                    resp = JSONResponse(
                        status_code=429,
                        content={
                            "error": "RateLimitExceeded",
                            "detail": f"Rate limit exceeded ({limit} requests per minute). Retry after {retry_after}s.",
                            "request_id": request_id,
                            "status_code": 429,
                        },
                    )
                    resp.headers["X-Request-ID"] = request_id
                    resp.headers["Retry-After"] = str(retry_after)
                    resp.headers["X-RateLimit-Limit"] = str(limit)
                    resp.headers["X-RateLimit-Remaining"] = "0"
                    _apply_security_headers(resp.headers)
                    return resp
                bucket.append(now)
                remaining = max(0, limit - len(bucket))

        start_time = time.perf_counter()

        response: Response = await call_next(request)

        duration_ms = round((time.perf_counter() - start_time) * 1000, 2)

        # Inject tracing, rate-limit, and HTTP security headers into response
        response.headers["X-Request-ID"] = request_id
        response.headers["X-Response-Time-Ms"] = str(duration_ms)
        if limit > 0:
            response.headers["X-RateLimit-Limit"] = str(limit)
            response.headers["X-RateLimit-Remaining"] = str(remaining)
        _apply_security_headers(response.headers)

        # Emit structured log entry
        log_payload = {
            "request_id": request_id,
            "method": request.method,
            "path": request.url.path,
            "status_code": response.status_code,
            "duration_ms": duration_ms,
            "client_ip": client_ip,
        }
        logger.info(json.dumps(log_payload))

        return response
