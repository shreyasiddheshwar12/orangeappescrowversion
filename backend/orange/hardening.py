"""Production safety: config checks, security headers, rate limits and the health check."""

import hashlib
import os
import time
from collections import defaultdict, deque
from typing import Callable

from fastapi import HTTPException, Request
from starlette.middleware.base import BaseHTTPMiddleware

DEFAULT_SECRETS = {"", "change-me-in-production", "replace-with-a-long-random-secret", "dev-only-secret"}


def is_production() -> bool:
    return os.environ.get("APP_ENV", "").lower() == "production"


def config_problems(env: dict | None = None) -> list[str]:
    """Settings that are unsafe in production. Empty means the config is fine."""
    env = os.environ if env is None else env
    problems = []
    secret = env.get("JWT_SECRET", "")
    if secret in DEFAULT_SECRETS or len(secret) < 32:
        problems.append("JWT_SECRET must be a random value of at least 32 characters.")
    if env.get("SEED_ENABLED", "false").lower() == "true":
        problems.append("SEED_ENABLED must be false. The demo seed wipes data and creates known passwords.")
    if env.get("PAYMENT_PROVIDER", "").lower() == "simulated":
        problems.append("PAYMENT_PROVIDER cannot be simulated in production.")
    for key in ("FRONTEND_URL", "BACKEND_PUBLIC_URL"):
        value = env.get(key, "")
        if not value.startswith("https://"):
            problems.append(f"{key} must be the public https:// address.")
    origins = [o.strip() for o in env.get("CORS_ORIGINS", env.get("FRONTEND_URL", "")).split(",") if o.strip()]
    if not origins or any(o == "*" or "localhost" in o or "127.0.0.1" in o for o in origins):
        problems.append("CORS_ORIGINS must list only your real https:// frontend address(es).")
    if "localhost" in env.get("MONGO_URL", "") or "in-memory" in env.get("MONGO_URL", ""):
        problems.append("MONGO_URL points at a local or in-memory database.")
    if not env.get("CLOUDINARY_URL") and not env.get("UPLOAD_DIR"):
        problems.append("Set CLOUDINARY_URL (or UPLOAD_DIR on a persistent disk) so uploaded photos and videos are not lost on restart.")
    return problems


def assert_production_config() -> None:
    """Refuse to start in production with unsafe settings, listing every problem at once."""
    if not is_production():
        return
    problems = config_problems()
    if problems:
        raise RuntimeError("Orange will not start in production until these are fixed:\n- " + "\n- ".join(problems))


class SecurityHeaders(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        if is_production():
            response.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
        return response


def client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def visitor_id(request: Request, salt: str) -> str:
    """A one-way id for counting unique visits without storing the IP."""
    raw = f"{salt}|{client_ip(request)}|{request.headers.get('user-agent', '')}"
    return hashlib.sha256(raw.encode()).hexdigest()[:24]


class RateLimit:
    """Sliding-window limit per client IP. Kept in memory, so each server instance counts separately."""

    def __init__(self, name: str, limit: int, window_seconds: int):
        self.name, self.limit, self.window = name, limit, window_seconds
        self.hits: dict[str, deque] = defaultdict(deque)

    def reset(self) -> None:
        self.hits.clear()

    async def __call__(self, request: Request) -> None:
        if os.environ.get("RATE_LIMITS", "on").lower() == "off":
            return
        now = time.monotonic()
        q = self.hits[client_ip(request)]
        while q and now - q[0] > self.window:
            q.popleft()
        if len(q) >= self.limit:
            retry = int(self.window - (now - q[0])) + 1
            raise HTTPException(status_code=429, detail="Too many attempts. Please wait a moment and try again.", headers={"Retry-After": str(retry)})
        q.append(now)
        if len(self.hits) > 50_000:  # keep memory bounded under abuse
            for ip in [ip for ip, d in self.hits.items() if not d or now - d[-1] > self.window]:
                del self.hits[ip]


login_limit = RateLimit("login", 10, 60)
signup_limit = RateLimit("signup", 5, 60)
redeem_limit = RateLimit("redeem", 30, 60)
growth_limit = RateLimit("growth", 10, 3600)
ALL_LIMITS = (login_limit, signup_limit, redeem_limit, growth_limit)


def health_route(get_db: Callable):
    async def health():
        try:
            await get_db().command("ping")
            return {"status": "ok"}
        except Exception:
            raise HTTPException(status_code=503, detail="Database unavailable")
    return health
