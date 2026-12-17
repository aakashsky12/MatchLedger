"""Same-origin browser API, bounded request bodies and process-local burst limits."""

from collections import OrderedDict, deque
import json
import logging
import re
from threading import Lock
from time import monotonic
from uuid import uuid4

from fastapi import HTTPException
from fastapi.responses import JSONResponse

logger = logging.getLogger("matchledger.requests")
if not logger.handlers:
    logger.addHandler(logging.StreamHandler())
logger.propagate = False
logger.setLevel(logging.INFO)


class Limits:
    def __init__(self):
        self.entries = OrderedDict()
        self.lock = Lock()

    def allow(self, key, count):
        with self.lock:
            now = monotonic()
            queue = self.entries.setdefault(key, deque())
            self.entries.move_to_end(key)
            if len(self.entries) > 4096:
                self.entries.popitem(last=False)
            while queue and queue[0] <= now - 60:
                queue.popleft()
            if len(queue) >= count:
                return False
            queue.append(now)
            return True


def password_policy(email, password):
    if (
        not isinstance(email, str)
        or len(email) > 254
        or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email)
    ):
        raise HTTPException(422, "Enter a valid email address.")
    if (
        not isinstance(password, str)
        or not 12 <= len(password) <= 256
        or len(set(password.strip())) < 5
        or email in password.lower()
        or "\0" in password
    ):
        raise HTTPException(
            422,
            "Choose 12–256 characters with at least five distinct characters and no email address.",
        )


def install(app):
    app.state.limits = Limits()

    @app.middleware("http")
    async def protect(request, call_next):
        started = monotonic()
        rid = uuid4().hex
        path = request.url.path.rstrip("/")
        response = None
        try:
            if request.method not in ("GET", "HEAD", "OPTIONS"):
                # An HTML form cannot supply this custom header. Do not enable cross-origin credentials.
                if request.headers.get("x-matchledger") != "1" or request.headers.get(
                    "sec-fetch-site"
                ) in ("cross-site", "same-site"):
                    raise HTTPException(
                        403, "Use the MatchLedger app or supply X-MatchLedger: 1."
                    )
                ip = request.client.host if request.client else "unknown"
                analysis = path.endswith("/documents/analyze")
                pdf = path.endswith("/documents/extract") or analysis
                auth = path.endswith(("/auth/login", "/auth/register"))
                bucket, count = (
                    ("auth", 15) if auth else ("pdf", 8) if pdf else ("write", 120)
                )
                if not app.state.limits.allow((ip, bucket), count):
                    raise HTTPException(
                        429,
                        "Too many requests. Retry in a minute.",
                        headers={"Retry-After": "60"},
                    )
                limit = (
                    256000
                    if analysis
                    else 8388608
                    if pdf
                    else 512000
                    if path.endswith("/batches")
                    else 32768
                )
                length = request.headers.get("content-length", "0")
                if not length.isdecimal() or len(length) > 10 or int(length) > limit:
                    raise HTTPException(413, "Request exceeds the size limit.")
                # Bound chunked bodies before FastAPI or PDF parsing buffers them.
                size = 0
                original = request._receive

                async def limited():
                    nonlocal size
                    message = await original()
                    size += len(message.get("body", b""))
                    if size > limit:
                        raise HTTPException(413, "Request exceeds the size limit.")
                    return message

                request._receive = limited
                await request.body()
            response = await call_next(request)
        except HTTPException as e:
            response = JSONResponse(
                {"detail": e.detail}, status_code=e.status_code, headers=e.headers
            )
        finally:
            route = getattr(request.scope.get("route"), "path", "unmatched")
            logger.info(
                json.dumps(
                    dict(
                        request_id=rid,
                        method=request.method,
                        route=route,
                        status=response.status_code if response else 500,
                        elapsed_ms=round(1000 * (monotonic() - started), 1),
                    )
                )
            )
        response.headers["X-Request-ID"] = rid
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        if path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        return response
