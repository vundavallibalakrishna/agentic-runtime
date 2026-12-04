"""Authenticate, tenant guard, CSRF and rate limit. Spec: docs/03-specs/01-api-bff.md §4."""

from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from ar_api.auth.csrf import csrf_ok, origin_ok
from ar_api.auth.tenant_hint import session_cookie, slug_of_scope
from ar_api.principal import classify_authorization
from ar_common.errors import ArError, ErrorCode, RateLimitedError, UnauthenticatedError
from ar_common.web.problems import problem_response

_PUBLIC = frozenset(
    {
        "/api/v1/meta",
        "/api/v1/auth/login",
        "/api/v1/auth/password-reset",
        "/api/v1/auth/password-reset/confirm",
        "/api/v1/auth/invitation",
        "/api/v1/auth/invitation/accept",
        "/api/v1/auth/oidc/start",
        "/api/v1/auth/callback",
        "/api/v1/.well-known/jwks.json",
        "/healthz",
        "/readyz",
        "/metrics",
        "/docs",
        "/api/docs",
        "/openapi.json",
        "/internal/v1/opa/bundles/ar.tar.gz",
    }
)
_UNSAFE = frozenset({"POST", "PUT", "PATCH", "DELETE"})


def is_public(path: str) -> bool:
    """Routes that do not require a principal."""
    external = path.startswith("/v1/") or path in {"/v1", "/.well-known/agent-card.json"}
    if path in _PUBLIC or path.startswith("/api/docs") or external:
        return True
    if path.startswith("/api/v1/hooks/routines/"):
        return True
    if path == "/api/v1/widget/sessions" or path.startswith("/api/v1/widget/integrations/"):
        return True
    if path.startswith("/api/v1/auth/guest/"):
        return True
    if path.startswith("/api/v1/review/"):
        return True
    return path.startswith("/api/v1/invitations/") and path.endswith(":accept")


class AuthenticateMiddleware:
    """Resolve a principal and reject anonymous callers on private routes."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        scope.setdefault("state", {})
        path = str(scope.get("path", ""))
        resolver = scope["app"].state.resolve_principal
        try:
            principal = await resolver(scope)
        except ArError as exc:
            # A dependency the loader needs (the session store on Valkey, the identity
            # database) was unavailable. Answer with the error's own status — 503 for a
            # Valkey timeout — not a bare 500 from the ASGI server, so the caller sees
            # words and can retry instead of a blank server error.
            response = problem_response(exc, instance=path, request_id=_request_id(scope))
            await response(scope, receive, send)
            return
        if principal is None and not is_public(path):
            response = problem_response(
                UnauthenticatedError(),
                instance=path,
                request_id=_request_id(scope),
            )
            await response(scope, receive, send)
            return
        if principal is not None and not _tenant_allowed(principal, path):
            response = problem_response(
                ArError(ErrorCode.TENANT_SUSPENDED, "tenant is suspended"),
                instance=path,
                request_id=_request_id(scope),
            )
            await response(scope, receive, send)
            return
        if principal is not None and getattr(principal, "user_status", "active") not in {
            "active",
            "invited",
        }:
            response = problem_response(
                ArError(ErrorCode.FORBIDDEN, "user is not active"),
                instance=path,
                request_id=_request_id(scope),
            )
            await response(scope, receive, send)
            return
        guest_blocked = principal is not None and getattr(principal, "kind", "") == "guest"
        if guest_blocked and not _guest_allowed(str(scope.get("method", "GET")), path):
            response = problem_response(
                ArError(ErrorCode.GUEST_FORBIDDEN, "guest_forbidden"),
                instance=path,
                request_id=_request_id(scope),
            )
            await response(scope, receive, send)
            return
        scope["state"]["principal"] = principal
        await self.app(scope, receive, send)


class CsrfMiddleware:
    """Session-authenticated unsafe requests must present the CSRF token."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope.get("method") not in _UNSAFE:
            await self.app(scope, receive, send)
            return
        # Public routes stay usable with a leftover session cookie. The dev
        # sign-in form switches users and does not carry the previous token.
        # A review decision is public so the link works, and it still checks
        # Origin, plus the session CSRF token when a session is present.
        path = str(scope.get("path", ""))
        if is_public(path) and not _review_decide(path):
            await self.app(scope, receive, send)
            return
        state = scope.get("state", {})
        principal = state.get("principal") if isinstance(state, dict) else None
        review = _review_decide(path)
        if principal is None or getattr(principal, "auth_method", "") != "session":
            if review and not _origin_allowed(scope):
                response = problem_response(
                    ArError(ErrorCode.CSRF_FAILED, "CSRF check failed"),
                    instance=path,
                    request_id=_request_id(scope),
                )
                await response(scope, receive, send)
                return
            await self.app(scope, receive, send)
            return
        header = _header(scope, b"x-csrf-token")
        origin = _header(scope, b"origin")
        settings = scope["app"].state.settings
        public_url = str(getattr(settings, "public_url", "http://localhost:3000"))
        env = str(getattr(getattr(settings, "env", ""), "value", getattr(settings, "env", "")))
        extra = str(getattr(settings, "csrf_allowed_origins", "") or "")
        allowed = [item.strip() for item in extra.split(",") if item.strip()]
        if not csrf_ok(header, getattr(principal, "csrf_token", None)) or not origin_ok(
            origin, public_url, allowed=allowed, dev=env in {"dev", "ci"}
        ):
            response = problem_response(
                ArError(ErrorCode.CSRF_FAILED, "CSRF check failed"),
                instance=str(scope.get("path", "")),
                request_id=_request_id(scope),
            )
            await response(scope, receive, send)
            return
        await self.app(scope, receive, send)


class RateLimitMiddleware:
    """Per-principal token bucket. Anonymous and public routes are not counted."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        state = scope.get("state", {})
        principal = state.get("principal") if isinstance(state, dict) else None
        path = str(scope.get("path", ""))
        if principal is None or is_public(path):
            await self.app(scope, receive, send)
            return
        limiter = scope["app"].state.rate_limiter
        limit = int(getattr(scope["app"].state, "rate_limit", 600))
        decision = await limiter.take(f"{principal.tenant_id}:{principal.id}", limit)
        if not decision.allowed:
            response = problem_response(
                RateLimitedError("rate limit exceeded", retry_after=int(decision.reset_s or 60)),
                instance=path,
                request_id=_request_id(scope),
            )
            await response(scope, receive, send)
            return
        used = max(int(decision.limit) - int(decision.remaining) - 1, 0)
        blocked = _plan_rpm(scope, principal, used, path)
        if blocked is not None:
            await blocked(scope, receive, send)
            return

        async def send_limits(message: dict[str, object]) -> None:
            if message["type"] == "http.response.start":
                raw_headers = message.get("headers", [])
                headers = list(raw_headers) if isinstance(raw_headers, list) else []
                headers.extend(
                    (
                        (b"ratelimit-limit", str(decision.limit).encode()),
                        (b"ratelimit-remaining", str(decision.remaining).encode()),
                        (b"ratelimit-reset", str(decision.reset_s).encode()),
                    )
                )
                message["headers"] = headers
            await send(message)

        await self.app(scope, receive, send_limits)  # type: ignore[arg-type]


def _plan_rpm(scope: Scope, principal: object, used: int, path: str) -> JSONResponse | None:
    """Apply the plan's ``api_rpm`` after the process bucket allows the call."""
    from ar_common.errors import PlanLimitReachedError  # noqa: PLC0415
    from ar_domain.identity.plan_limits import guard  # noqa: PLC0415

    chat = getattr(scope["app"].state, "chat", None)
    tenant_id = getattr(principal, "tenant_id", None)
    if chat is None or tenant_id is None:
        return None
    try:
        guard(chat, tenant_id, "api_rpm", 1, current=used)
    except PlanLimitReachedError as exc:
        return problem_response(exc, instance=path, request_id=_request_id(scope))
    return None


def presented_credential(scope: Scope) -> tuple[str, str] | None:
    """Return the credential kind and value, if the request has one."""
    if str(scope.get("path", "")).startswith("/api/v1/widget/"):
        cookie = _cookie(scope, "ar_widget_session")
        return ("widget", cookie) if cookie else None
    header = _header(scope, b"authorization")
    # One browser may hold a session for each workspace of the install: the request
    # says which one it means.
    cookie = _cookie(scope, session_cookie(slug_of_scope(scope)))
    found = classify_authorization(header, cookie)
    if found is None:
        guest = _cookie(scope, "ar_guest_session") or _header(scope, b"x-guest-session")
        if guest:
            return "guest", guest
    if found is None:
        return None
    return found.kind, found.value


# Extra GET prefixes a pack may register. Core keeps the sealed-item read.
_GUEST_GET_PREFIXES: list[list[str]] = [["api", "v1", "evidence"]]


def allow_guest_get(*parts: str) -> None:
    """Let a signed-in guest GET one path prefix. A pack calls this when it mounts."""
    prefix = list(parts)
    if prefix not in _GUEST_GET_PREFIXES:
        _GUEST_GET_PREFIXES.append(prefix)


def _guest_allowed(method: str, path: str) -> bool:
    if path.startswith("/api/v1/auth/guest/") or path.startswith("/api/v1/ext/"):
        return True
    if path.startswith("/api/v1/guest/agents/"):
        return True
    if path in {"/api/v1/auth/session", "/api/v1/auth/logout"}:
        return True
    if method != "GET":
        return False
    parts = path.strip("/").split("/")
    return any(
        len(parts) > len(prefix) and parts[: len(prefix)] == prefix
        for prefix in _GUEST_GET_PREFIXES
    )


def _tenant_allowed(principal: object, path: str) -> bool:
    status = getattr(principal, "tenant_status", "active")
    if status == "active":
        return True
    kind = getattr(principal, "kind", "")
    return kind == "platform_admin" and path.startswith("/api/v1/platform/")


def _review_decide(path: str) -> bool:
    """The public one-item decision. Other public routes do not take this check."""
    return path.startswith("/api/v1/review/") and ":decide" in path


def _origin_allowed(scope: Scope) -> bool:
    origin = _header(scope, b"origin")
    settings = scope["app"].state.settings
    public_url = str(getattr(settings, "public_url", "http://localhost:3000"))
    env = str(getattr(getattr(settings, "env", ""), "value", getattr(settings, "env", "")))
    extra = str(getattr(settings, "csrf_allowed_origins", "") or "")
    allowed = [item.strip() for item in extra.split(",") if item.strip()]
    return origin_ok(origin, public_url, allowed=allowed, dev=env in {"dev", "ci"})


def _header(scope: Scope, name: bytes) -> str | None:
    for key, value in scope.get("headers", []):
        if key.lower() == name:
            return str(value.decode())
    return None


def _cookie(scope: Scope, name: str) -> str | None:
    raw = _header(scope, b"cookie")
    if not raw:
        return None
    for part in raw.split(";"):
        key, _, value = part.strip().partition("=")
        if key == name:
            return value
    return None


def _request_id(scope: Scope) -> str:
    state = scope.get("state", {})
    if isinstance(state, dict) and isinstance(state.get("request_id"), str):
        return str(state["request_id"])
    return ""
