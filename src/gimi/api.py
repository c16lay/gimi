"""The HTTP API.

Each endpoint is thin on purpose: check who is calling, check the rate limit,
hand the content to engine.scan(), log the verdict, answer. All detection
logic lives in engine.py and the detectors, where it can be tested without a
web server.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from contextlib import asynccontextmanager
from datetime import datetime, timedelta
from pathlib import Path
from typing import Annotated, Any

import sqlalchemy as sa
from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from . import POLICY_VERSION, __version__, db
from .config import get_settings
from .engine import scan
from .fetch import FetchError, fetch
from .ratelimit import SlidingWindow
from .schema import AccessRequest, KeyCreate, ScanRequest, ScanResponse

WEB_DIR = Path(__file__).parent / "web"

key_limiter = SlidingWindow()
ip_limiter = SlidingWindow()

CSP = (
    "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
    "font-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; "
    "form-action 'self'"
)
NO_CSP_PATHS = ("/docs", "/redoc", "/openapi.json")


class LimitBody:
    """Refuse request bodies over the size limit.

    The Content-Length header is checked first, which is cheap. But a client
    can leave that header out and stream as much as it likes, so the bytes
    are also counted as they arrive.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        limit = get_settings().max_body_bytes
        too_large = _error(413, "body_too_large", f"The request body is over {limit} bytes.")

        declared = dict(scope["headers"]).get(b"content-length")
        if declared and declared.isdigit() and int(declared) > limit:
            await too_large(scope, receive, send)
            return

        seen = 0
        exceeded = False

        async def counted() -> Message:
            nonlocal seen, exceeded
            message = await receive()
            if message["type"] == "http.request":
                seen += len(message.get("body", b""))
                if seen > limit:
                    exceeded = True
                    # Tell the app the client went away, so it stops reading.
                    return {"type": "http.disconnect"}
            return message

        async def guarded(message: Message) -> None:
            if not exceeded:
                await send(message)

        try:
            await self.app(scope, counted, guarded)
        except Exception:
            if not exceeded:
                raise
        if exceeded:
            await too_large(scope, receive, send)


def _error(
    status: int, code: str, message: str, headers: dict[str, str] | None = None
) -> JSONResponse:
    return JSONResponse(
        {"error": {"code": code, "message": message}}, status_code=status, headers=headers
    )


@asynccontextmanager
async def lifespan(_app: FastAPI):
    db.init_db()
    yield


app = FastAPI(
    title="gimi",
    version=__version__,
    summary="Pre-trade data firewall: screens web content before a trading model reads it.",
    lifespan=lifespan,
)
app.add_middleware(LimitBody)


@app.middleware("http")
async def security_headers(request: Request, call_next: Callable[[Request], Awaitable[Any]]) -> Any:
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["X-Frame-Options"] = "DENY"
    if not request.url.path.startswith(NO_CSP_PATHS):
        response.headers["Content-Security-Policy"] = CSP
    if request.url.path.startswith("/v1/"):
        response.headers["Cache-Control"] = "no-store"
    return response


@app.exception_handler(StarletteHTTPException)
async def http_error(_request: Request, exc: StarletteHTTPException) -> JSONResponse:
    detail = (
        exc.detail
        if isinstance(exc.detail, dict)
        else {"code": "error", "message": str(exc.detail)}
    )
    return _error(exc.status_code, detail["code"], detail["message"], getattr(exc, "headers", None))


@app.exception_handler(RequestValidationError)
async def validation_error(_request: Request, exc: RequestValidationError) -> JSONResponse:
    first = exc.errors()[0] if exc.errors() else {}
    where = ".".join(str(p) for p in first.get("loc", []) if p != "body")
    message = str(first.get("msg", "invalid request")).removeprefix("Value error, ")
    return _error(422, "invalid_request", f"{where}: {message}" if where else message)


def fail(
    status: int, code: str, message: str, headers: dict[str, str] | None = None
) -> HTTPException:
    return HTTPException(status, {"code": code, "message": message}, headers)


# --------------------------------------------------------------------- auth


def client_ip(request: Request) -> str:
    if get_settings().trust_proxy:
        forwarded = request.headers.get("x-forwarded-for")
        if forwarded:
            return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def current_key(request: Request) -> dict:
    """Who is calling. Every /v1 endpoint except the public ones depends on this."""
    header = request.headers.get("authorization", "")
    scheme, _, token = header.partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        raise fail(
            401,
            "missing_key",
            "Send your API key as: Authorization: Bearer <key>",
            {"WWW-Authenticate": "Bearer"},
        )
    key = db.find_key(token.strip())
    if key is None:
        raise fail(401, "invalid_key", "This API key is not valid or has been revoked.")
    return key


def admin_key(key: Annotated[dict, Depends(current_key)]) -> dict:
    if key["role"] != "admin":
        raise fail(403, "admin_only", "This action needs an admin key.")
    return key


Key = Annotated[dict, Depends(current_key)]
Admin = Annotated[dict, Depends(admin_key)]


def scope_of(key: dict) -> str | None:
    """Which scans a key may read: an admin all of them (None), a user its own."""
    return None if key["role"] == "admin" else key["id"]


def limit_key(key: dict) -> None:
    limit = key["rate_per_min"] or get_settings().default_rate_per_min
    allowed, retry = key_limiter.allow(key["id"], limit)
    if not allowed:
        raise fail(
            429,
            "rate_limited",
            f"This key is limited to {limit} requests per minute.",
            {"Retry-After": str(retry)},
        )


def limit_ip(request: Request, bucket: str, limit: int) -> None:
    allowed, retry = ip_limiter.allow(f"{bucket}:{client_ip(request)}", limit)
    if not allowed:
        raise fail(
            429,
            "rate_limited",
            f"Too many requests. Try again in {retry} seconds.",
            {"Retry-After": str(retry)},
        )


# --------------------------------------------------------------------- scan


def _run_scan(body: ScanRequest, *, key_id: str | None, is_demo: bool) -> ScanResponse:
    html, text, url, fetch_ms = body.html, body.text, body.url, 0.0
    if html is None and text is None:
        # Only a URL was sent: fetch it (the slow path).
        if is_demo or not get_settings().allow_fetch:
            raise fail(
                400,
                "fetch_disabled",
                "Fetching is turned off. Send the page content in 'html' or 'text'.",
            )
        try:
            url, html, fetch_ms = fetch(url or "")
        except FetchError as exc:
            raise fail(422, "fetch_failed", str(exc)) from exc

    result = scan(
        url=url, html=html, text=text, return_clean_text=body.return_clean_text, fetch_ms=fetch_ms
    )
    db.log_scan(
        result.response,
        key_id=key_id,
        content=html if html is not None else (text or ""),
        preview=result.page.title or result.page.visible_text,
        is_demo=is_demo,
    )
    return result.response


@app.post("/v1/scan", response_model=ScanResponse, tags=["scan"])
def scan_endpoint(body: ScanRequest, key: Key) -> ScanResponse:
    """Screen one page. Send the HTML you scraped and the URL it came from."""
    limit_key(key)
    return _run_scan(body, key_id=key["id"], is_demo=False)


@app.post("/v1/demo/scan", response_model=ScanResponse, tags=["scan"])
def demo_scan(body: ScanRequest, request: Request) -> ScanResponse:
    """Public try-it endpoint for the landing page. Small inputs, no fetching."""
    settings = get_settings()
    limit_ip(request, "demo", settings.demo_rate_per_min)
    if len(body.html or body.text or "") > settings.demo_max_chars:
        raise fail(
            413, "demo_too_large", f"The demo accepts up to {settings.demo_max_chars} characters."
        )
    return _run_scan(body, key_id=None, is_demo=True)


# ---------------------------------------------------------------- dashboard


@app.get("/v1/me", tags=["account"])
def me(key: Key) -> dict:
    limit = key["rate_per_min"] or get_settings().default_rate_per_min
    midnight = db.now_utc().replace(hour=0, minute=0, second=0, microsecond=0)
    return {
        "key": key,
        "rate_per_min": limit,
        "scans_today": db.count_scans_since(key["id"], midnight),
        "scans_30d": db.count_scans_since(key["id"], midnight - timedelta(days=29)),
        "engine_version": __version__,
        "policy_version": POLICY_VERSION,
        "fetch_enabled": get_settings().allow_fetch,
    }


@app.get("/v1/scans", tags=["log"])
def scans_list(
    key: Key,
    verdict: Annotated[str | None, Query(pattern="^(PASS|FLAG|HOLD|BLOCK)$")] = None,
    domain: Annotated[str | None, Query(max_length=255)] = None,
    before: datetime | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> dict:
    items = db.list_scans(
        key_id=scope_of(key), verdict=verdict, domain=domain, before=before, limit=limit
    )
    return {"items": items, "next_before": items[-1]["created_at"] if len(items) == limit else None}


@app.get("/v1/scans/{scan_id}", tags=["log"])
def scans_get(scan_id: str, key: Key) -> dict:
    item = db.get_scan(scan_id, key_id=scope_of(key))
    if item is None:
        raise fail(404, "not_found", "No scan with this id.")
    return item


@app.get("/v1/stats", tags=["log"])
def stats(key: Key, days: Annotated[int, Query(ge=1, le=30)] = 1) -> dict:
    return db.stats(key_id=scope_of(key), days=days)


# --------------------------------------------------------------------- keys


@app.get("/v1/keys", tags=["keys"])
def keys_list(_admin: Admin) -> dict:
    return {"items": db.list_keys()}


@app.post("/v1/keys", status_code=201, tags=["keys"])
def keys_create(body: KeyCreate, _admin: Admin) -> dict:
    record, plaintext = db.create_key(body.name.strip(), body.role, body.rate_per_min)
    # The key itself is returned here and never again; only its hash is stored.
    return {"key": record, "secret": plaintext}


@app.delete("/v1/keys/{key_id}", tags=["keys"])
def keys_revoke(key_id: str, admin: Admin) -> dict:
    if key_id == admin["id"] and db.count_admin_keys() <= 1:
        raise fail(
            409, "last_admin", "This is the only admin key. Create another before revoking it."
        )
    if not db.revoke_key(key_id):
        raise fail(404, "not_found", "No active key with this id.")
    return {"revoked": key_id}


# ---------------------------------------------------------- access requests


@app.post("/v1/access-requests", status_code=201, tags=["access"])
def access_request(body: AccessRequest, request: Request) -> dict:
    limit_ip(request, "access", 5)
    db.add_access_request(body.email, body.firm, body.note)
    return {"received": True}


@app.get("/v1/access-requests", tags=["access"])
def access_requests_list(_admin: Admin) -> dict:
    return {"items": db.list_access_requests()}


# ------------------------------------------------------------- health, web


@app.get("/healthz", tags=["health"])
def healthz() -> JSONResponse:
    try:
        with db.get_engine().connect() as conn:
            conn.execute(sa.text("SELECT 1"))
    except sa.exc.SQLAlchemyError:
        return JSONResponse({"status": "degraded", "database": "unreachable"}, status_code=503)
    return JSONResponse({"status": "ok", "version": __version__, "policy_version": POLICY_VERSION})


@app.get("/", include_in_schema=False)
def landing() -> FileResponse:
    return FileResponse(WEB_DIR / "index.html")


@app.get("/app", include_in_schema=False)
def dashboard() -> FileResponse:
    return FileResponse(WEB_DIR / "app.html")


app.mount("/static", StaticFiles(directory=WEB_DIR / "static"), name="static")
