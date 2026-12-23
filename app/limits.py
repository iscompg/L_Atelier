"""Request limits for sign-in, AI, uploads and simulations, counted in the API process.

RATE_LIMITS  comma-separated category=count/seconds, for example "login=20/300,ai=30/60". Categories not named keep their
             default; "off" turns every limit off (used by the test suite). Defaults are below.

Only POST requests count, and knowledge searches. Sign-in attempts are counted per client address; other requests against the session that sends them (the digest of its token, so the token is
never kept) or, without one, against the client address. Behind the reverse proxy, uvicorn takes the client address from
X-Forwarded-For only when the proxy connects from 127.0.0.1 (its default --forwarded-allow-ips). Counts live in memory and
are lost on restart; with several API processes each counts on its own. The per-username sign-in throttle in app/auth.py
still applies on top.
"""
import hashlib
import os
import re
from collections import OrderedDict, deque
from threading import Lock
from time import monotonic

from fastapi.responses import JSONResponse

DEFAULTS = {"login": (20, 300), "ai": (30, 60), "upload": (20, 300), "simulation": (10, 60)}
MAX_TRACKED = 20_000
CATEGORIES = (
    ("login", re.compile(r"^/auth/(login|browser-login|register|password|invitations/accept)$")),
    ("ai", re.compile(r"^/(ai|agents)/|^/(memory|knowledge)/search$")),
    ("upload", re.compile(r"^/setup/imports/|^/knowledge/(file|[^/]+/reindex)$")),
    ("simulation", re.compile(r"^/(simulation|what-if)/|^/monitor/(run|proposals/[^/]+/review)$")),
)
COUNTED_GETS = re.compile(r"^/knowledge/search$")  # each search computes an embedding


def parse(value):
    value = (value or "").strip().lower()
    if value == "off":
        return {}
    limits = dict(DEFAULTS)
    for part in filter(None, (p.strip() for p in value.split(","))):
        match = re.fullmatch(r"([a-z]+)=(\d+)/(\d+)", part)
        if not match or match[1] not in DEFAULTS or int(match[2]) < 1 or int(match[3]) < 1:
            raise ValueError(f"RATE_LIMITS: expected category=count/seconds with a category from {', '.join(DEFAULTS)}")
        limits[match[1]] = (int(match[2]), int(match[3]))
    return limits


def category(method, path):
    if method != "POST" and not (method == "GET" and COUNTED_GETS.search(path)):
        return None
    return next((name for name, pattern in CATEGORIES if pattern.search(path)), None)


def client_key(request, name):
    # Sign-in is always counted per address: otherwise a made-up token in each request would start a fresh count.
    token = "" if name == "login" else request.headers.get("authorization", "").removeprefix("Bearer ").strip() or request.cookies.get("latelier_session", "")
    if token:
        return "s:" + hashlib.sha256(token.encode()).hexdigest()[:32]
    return "a:" + (request.client.host if request.client else "unknown")


class Limiter:
    def __init__(self, limits):
        self.limits, self.hits, self.lock = limits, OrderedDict(), Lock()

    def check(self, name, key):
        """Count one request; return the seconds to wait if it is over the limit, else None."""
        count, window = self.limits[name]
        now = monotonic()
        with self.lock:
            times = self.hits.setdefault((name, key), deque())
            while times and times[0] <= now - window:
                times.popleft()
            self.hits.move_to_end((name, key))
            while len(self.hits) > MAX_TRACKED:
                self.hits.popitem(last=False)
            if len(times) >= count:
                return max(1, int(times[0] + window - now) + 1)
            times.append(now)
        return None


def middleware(app):
    limiter = Limiter(parse(os.getenv("RATE_LIMITS")))

    @app.middleware("http")
    async def limit_requests(request, call_next):
        name = category(request.method, request.url.path)
        if name in limiter.limits:
            wait = limiter.check(name, client_key(request, name))
            if wait is not None:
                return JSONResponse({"detail": f"Too many requests. Try again in {wait} seconds."}, status_code=429,
                                    headers={"Retry-After": str(wait), "Cache-Control": "no-store"})
        return await call_next(request)
    return limiter
