"""Opaque sessions, sent as a bearer token or, for the browser frontend, as an HttpOnly cookie. Membership and restaurant scope are resolved inside each transaction."""
import hashlib
import re
import secrets
import sys
from collections import OrderedDict
from getpass import getpass
from threading import Lock
from time import monotonic
from typing import Literal

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field, SecretStr

from app import settings
from app.db import database_engine

router = APIRouter(prefix="/auth")
hasher = PasswordHasher()
# The browser frontend keeps its session in this cookie, which page scripts cannot read. Requests that change something must also carry
# CSRF_HEADER: another site cannot add a custom header to a request without a CORS preflight, and the API allows no other origin.
COOKIE, CSRF_HEADER, SESSION_SECONDS = "latelier_session", "x-latelier-csrf", 8 * 3600
TOKEN = re.compile(r"[A-Za-z0-9_-]{43}")
dummy_hash = hasher.hash(secrets.token_urlsafe(32))


# Failed sign-ins per username, in this process only. It slows password guessing; it does not replace a reverse proxy limit.
MAX_FAILURES, WINDOW, MAX_TRACKED = 10, 300, 10_000
failures, failures_lock = OrderedDict(), Lock()


def throttle(username):
    with failures_lock:
        recent = [t for t in failures.get(username, ()) if t > monotonic() - WINDOW]
    if len(recent) >= MAX_FAILURES:
        raise HTTPException(429, "Too many failed sign-ins. Try again in a few minutes.", headers={"Retry-After": str(WINDOW)})


def record_attempt(username, ok):
    with failures_lock:
        if ok:
            failures.pop(username, None)
            return
        failures[username] = [t for t in failures.get(username, ()) if t > monotonic() - WINDOW] + [monotonic()]
        failures.move_to_end(username)
        while len(failures) > MAX_TRACKED:
            failures.popitem(last=False)


class Credentials(BaseModel):
    model_config = ConfigDict(extra="forbid")
    username: str = Field(pattern=r"^[a-zA-Z0-9_.@-]{1,100}$")
    password: SecretStr = Field(min_length=1, max_length=256)


class Selection(BaseModel):
    model_config = ConfigDict(extra="forbid")
    restaurant_id: int = Field(gt=0)


def new_user(conn, credentials):
    password = credentials.password.get_secret_value()
    if len(password) < 12:
        raise HTTPException(422, "Use at least 12 characters.")
    uid = conn.exec_driver_sql("INSERT INTO users(username,password_hash) VALUES (%s,%s) "
        "ON CONFLICT DO NOTHING RETURNING id", (credentials.username.lower(), hasher.hash(password))).scalar()
    if uid is None:
        raise HTTPException(409, "Username unavailable.")
    return uid


def bootstrap(conn, credentials):
    conn.exec_driver_sql("SELECT id FROM restaurants WHERE id=1 FOR UPDATE").scalar_one()
    if conn.exec_driver_sql("SELECT 1 FROM restaurant_memberships WHERE restaurant_id=1 AND role='owner'").first():
        raise ValueError("Demo owner already configured.")
    uid = new_user(conn, credentials)
    conn.exec_driver_sql("INSERT INTO restaurant_memberships VALUES (%s,1,'owner')", (uid,))


@router.get("/options")
def options():
    """What the sign-in screen may offer. Public, and holds no secret."""
    return {"registration": settings.registration_open()}


def require_csrf(request):
    if request.headers.get(CSRF_HEADER) != "1":
        raise HTTPException(403, "Request refused: missing the frontend's request header.")


@router.post("/register", status_code=201)
def register(body: Credentials, request: Request):
    if not settings.registration_open():
        raise HTTPException(403, "Registration is turned off. Ask the restaurant owner for an account.")
    with request.app.state.db.begin() as conn:
        return {"user_id": new_user(conn, body)}


def open_session(body, request):
    throttle(body.username.lower())
    with request.app.state.db.begin() as conn:
        user = conn.exec_driver_sql("SELECT id,password_hash FROM users WHERE username=%s",
                                    (body.username.lower(),)).first()
        try:
            hasher.verify(user.password_hash if user else dummy_hash, body.password.get_secret_value())
        except VerifyMismatchError:
            user = None
        record_attempt(body.username.lower(), bool(user))
        if not user:
            raise HTTPException(401, "Invalid credentials.")
        conn.exec_driver_sql("DELETE FROM auth_sessions WHERE expires_at<=clock_timestamp()")
        token = secrets.token_urlsafe(32)
        digest = hashlib.sha256(token.encode()).hexdigest()
        conn.exec_driver_sql("""INSERT INTO auth_sessions VALUES (%s,%s,
            (SELECT min(restaurant_id) FROM restaurant_memberships WHERE user_id=%s),now()+interval '8 hours')""",
            (digest,user.id,user.id))
        return token


@router.post("/login")
def login(body: Credentials, request: Request):
    return {"access_token": open_session(body, request), "token_type": "bearer"}


@router.post("/browser-login")
def browser_login(body: Credentials, request: Request, response: Response):
    """Sign in for the browser frontend. The token goes only into an HttpOnly, Secure, SameSite=Strict cookie."""
    require_csrf(request)
    response.set_cookie(COOKIE, open_session(body, request), max_age=SESSION_SECONDS, httponly=True, secure=True, samesite="strict", path="/")
    return {"ok": True}


def session(conn, request):
    match = re.fullmatch(r"Bearer ([A-Za-z0-9_-]{43})", request.headers.get("Authorization", ""), re.I)
    token = match[1] if match else None
    if token is None and TOKEN.fullmatch(cookie := request.cookies.get(COOKIE, "")):
        if request.method not in ("GET", "HEAD", "OPTIONS"):
            require_csrf(request)
        token = cookie
    if token:
        digest = hashlib.sha256(token.encode()).hexdigest()
        row = conn.exec_driver_sql("""SELECT s.token_hash,s.user_id,s.restaurant_id,m.role,u.username,
            EXISTS(SELECT FROM platform_admins a WHERE a.user_id=s.user_id) AS platform_admin
            FROM auth_sessions s JOIN users u ON u.id=s.user_id LEFT JOIN restaurant_memberships m
            ON m.user_id=s.user_id AND m.restaurant_id=s.restaurant_id
            WHERE token_hash=%s AND expires_at>clock_timestamp()""", (digest,)).first()
        if row:
            return row
    raise HTTPException(401, "Sign in required.", headers={"WWW-Authenticate":"Bearer"})


@router.get("/me")
def current_user(request: Request):
    with request.app.state.db.connect() as conn:
        s = session(conn, request)
        memberships = conn.exec_driver_sql("""SELECT r.id,r.name,m.role FROM restaurant_memberships m
            JOIN restaurants r ON r.id=m.restaurant_id WHERE user_id=%s ORDER BY r.id""",(s.user_id,)).mappings().all()
        return {"id":s.user_id,"username":s.username,"restaurant_id":s.restaurant_id if s.role else None,
                "memberships":memberships,"platform_admin":s.platform_admin}


@router.post("/restaurant")
def select_restaurant(body: Selection, request: Request):
    with request.app.state.db.begin() as conn:
        s = session(conn, request)
        updated = conn.exec_driver_sql("""UPDATE auth_sessions SET restaurant_id=%s WHERE token_hash=%s
            AND EXISTS(SELECT FROM restaurant_memberships WHERE user_id=%s AND restaurant_id=%s) RETURNING restaurant_id""",
            (body.restaurant_id,s.token_hash,s.user_id,body.restaurant_id)).scalar()
        if updated is None:
            raise HTTPException(403, "Membership required.")
        return {"restaurant_id":updated}


@router.post("/logout")
def logout(request: Request, response: Response):
    with request.app.state.db.begin() as conn:
        s = session(conn, request)
        conn.exec_driver_sql("DELETE FROM auth_sessions WHERE token_hash=%s",(s.token_hash,))
    response.delete_cookie(COOKIE, path="/", secure=True, httponly=True, samesite="strict")
    return {"ok":True}


class PasswordChange(BaseModel):
    model_config = ConfigDict(extra="forbid")
    current: SecretStr = Field(min_length=1, max_length=256)
    new: SecretStr = Field(min_length=12, max_length=256)


@router.post("/password")
def change_password(body: PasswordChange, request: Request):
    """Change the signed-in user's password and end every other session of that user."""
    with request.app.state.db.begin() as conn:
        s = session(conn, request)
        throttle(s.username)
        stored = conn.exec_driver_sql("SELECT password_hash FROM users WHERE id=%s FOR UPDATE", (s.user_id,)).scalar_one()
        try:
            ok = hasher.verify(stored, body.current.get_secret_value())
        except VerifyMismatchError:
            ok = False
        record_attempt(s.username, ok)
        if not ok:
            raise HTTPException(403, "The current password is wrong.")
        conn.exec_driver_sql("UPDATE users SET password_hash=%s WHERE id=%s", (hasher.hash(body.new.get_secret_value()), s.user_id))
        conn.exec_driver_sql("DELETE FROM auth_sessions WHERE user_id=%s AND token_hash<>%s", (s.user_id, s.token_hash))
    return {"ok": True}


KITCHEN = {"/menu","/orders","/orders/{order_id}/status","/inventory","/inventory/alerts",
           "/operations/stations","/operations/recipes","/operations/suppliers",
           "/analytics/operations/shortages","/analytics/operations/kitchen","/analytics/operations/bottlenecks"}
SERVICE = {"/menu","/orders","/orders/{order_id}/status","/operations/tables"}


def authorize(request: Request):
    path = request.scope["route"].path
    with request.app.state.db.begin() as conn:
        if request.method == "GET" or path in ("/ai/chat", "/ai/agent", "/ai/adaptive", "/ai/recover/{key}", "/ai/with-memory", "/memory/search", "/agents/{name}", "/agents/manager", "/agents/assistant", "/agents/goals", "/agents/collaborate",
                                             "/simulation/run", "/simulation/capacity", "/what-if/analyse"):
            conn.exec_driver_sql("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        s = session(conn, request)
        allowed = s.role in ("owner","manager")
        if s.role == "kitchen_staff":
            allowed = path in KITCHEN and request.method != "POST"
        if s.role == "service_staff":
            allowed = path in SERVICE
        if path in ('/knowledge','/knowledge/search') and request.method == 'GET':
            allowed = True
        if path in ('/memory','/memory/options','/memory/search','/memory/{key}','/memory/{key}/approve'):
            allowed = s.role in ('owner','manager','service_staff','kitchen_staff')
        if s.role is None:  # no membership in the selected restaurant, platform administrators included
            allowed = False
        if not allowed:
            raise HTTPException(403, "Insufficient restaurant permissions.")
        conn.exec_driver_sql("SELECT set_config('arora.restaurant_id',%s,true)",(str(s.restaurant_id),))
        request.state.restaurant_id = s.restaurant_id
        request.state.user_id = s.user_id
        request.state.conn = conn
        request.state.role = s.role
        yield


class Grant(BaseModel):
    model_config = ConfigDict(extra="forbid")
    user_id: int = Field(gt=0)
    role: Literal["manager","kitchen_staff","service_staff"]


@router.post("/memberships")
def grant(body: Grant, request: Request):
    with request.app.state.db.begin() as conn:
        s = session(conn, request)
        if s.role != "owner":
            raise HTTPException(403, "Owner permission required.")
        if not conn.exec_driver_sql("SELECT 1 FROM users WHERE id=%s",(body.user_id,)).first():
            raise HTTPException(404, "User not found.")
        result = conn.exec_driver_sql("""INSERT INTO restaurant_memberships VALUES (%s,%s,%s)
            ON CONFLICT(user_id,restaurant_id) DO UPDATE SET role=excluded.role
            WHERE restaurant_memberships.role<>'owner' RETURNING role""",(body.user_id,s.restaurant_id,body.role)).scalar()
        if result is None:
            raise HTTPException(403, "Owner membership is protected.")
        return {"role":result}


@router.get("/memberships")
def members(request: Request):
    with request.app.state.db.connect() as conn:
        s = session(conn, request)
        if s.role != "owner":
            raise HTTPException(403, "Owner permission required.")
        return conn.exec_driver_sql("""SELECT u.id AS user_id,u.username,m.role FROM restaurant_memberships m JOIN users u ON u.id=m.user_id
            WHERE m.restaurant_id=%s ORDER BY u.username""", (s.restaurant_id,)).mappings().all()


@router.delete("/memberships/{user_id}")
def revoke(user_id: int, request: Request):
    """Remove someone's access. Their open sessions lose this restaurant at the next request."""
    with request.app.state.db.begin() as conn:
        s = session(conn, request)
        if s.role != "owner":
            raise HTTPException(403, "Owner permission required.")
        removed = conn.exec_driver_sql("DELETE FROM restaurant_memberships WHERE user_id=%s AND restaurant_id=%s AND role<>'owner' RETURNING user_id",
                                       (user_id, s.restaurant_id)).scalar()
        if removed is None:
            raise HTTPException(404, "No removable member with that number.")
    return {"removed": removed}


if __name__ == "__main__":
    if not sys.stdin.isatty():
        raise SystemExit("Run owner setup from an interactive terminal.")
    try:
        credentials = Credentials(username=input("New demo owner username: ").strip(), password=getpass("Password: "))
        with database_engine().begin() as connection:
            bootstrap(connection, credentials)
        print("Demo owner created.")
    except (ValueError, HTTPException) as exc:
        raise SystemExit(exc.detail if isinstance(exc, HTTPException) else "Invalid input or owner already configured.") from None
