"""Platform administration, invitations and restaurant requests.

Roles: a platform administrator is global (table platform_admins) and is not a restaurant role. Administrators create restaurants,
assign or invite their first owner and decide restaurant requests. They hold no restaurant membership, so the tenant views stay
closed to them: they see restaurant names, owners and member counts, never orders, stock, staff or sales.

Restaurant roles (owner, manager, kitchen_staff, service_staff) are unchanged. An owner can invite staff to their own restaurant,
never an owner or an administrator. Anyone signed in may request a restaurant; an administrator approves or rejects the request.

Every administrative request is recorded in platform_audit, including reads.

Administrators are created only from a terminal with database access:
    python -m app.platform create-admin
It asks for a new username and either a typed password or a generated one shown once. Existing accounts are never promoted.
"""
import hashlib
import json
import secrets
import sys
from getpass import getpass
from typing import Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, SecretStr

from app.auth import Credentials, hasher, new_user, require_csrf, session
from app.db import database_engine
from app.onboarding import Profile

platform = APIRouter(prefix="/platform")
invites = APIRouter(prefix="/auth/invitations")
requests_router = APIRouter(prefix="/restaurants")
INVITE_DAYS = 7
STAFF_ROLES = ("manager", "kitchen_staff", "service_staff")


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


def token_pair():
    token = secrets.token_urlsafe(32)
    return token, hashlib.sha256(token.encode()).hexdigest()


def audit(conn, actor, action, restaurant_id=None, subject_user=None, **detail):
    conn.exec_driver_sql("INSERT INTO platform_audit(actor,action,restaurant_id,subject_user,detail) VALUES (%s,%s,%s,%s,%s::jsonb)",
                         (actor, action, restaurant_id, subject_user, json.dumps(detail, default=str)))


def admin_session(conn, request, action, **detail):
    """The signed-in platform administrator, with the request recorded. Anyone else gets 403, and the refusal is recorded too
    (in its own transaction, because the request's transaction is rolled back)."""
    s = session(conn, request)
    if not s.platform_admin:
        with request.app.state.db.begin() as other:
            audit(other, s.user_id, "refused_" + action, **detail)
        raise HTTPException(403, "Platform administrator permission required.")
    audit(conn, s.user_id, action, **detail)
    return s


def invite(conn, actor, restaurant_id, username, role):
    username = username.lower()
    if conn.exec_driver_sql("SELECT 1 FROM invitations WHERE restaurant_id=%s AND username=%s AND accepted_at IS NULL AND revoked_at IS NULL AND expires_at>now()",
                            (restaurant_id, username)).first():
        raise HTTPException(409, "That person already has an open invitation to this restaurant.")
    token, digest = token_pair()
    row = conn.exec_driver_sql(f"""INSERT INTO invitations(token_hash,restaurant_id,role,username,created_by,expires_at)
        VALUES (%s,%s,%s,%s,%s,now()+interval '{INVITE_DAYS} days') RETURNING id, expires_at""", (digest, restaurant_id, role, username, actor)).one()
    return {"invitation_id": row.id, "username": username, "role": role, "expires_at": row.expires_at,
            "token": token, "activation_path": f"/#/activate?token={token}"}


# Platform administrators


class NewOwner(Strict):
    user_id: int | None = Field(default=None, gt=0)
    username: str | None = Field(default=None, pattern=r"^[a-zA-Z0-9_.@-]{1,100}$")


class NewRestaurant(Profile):
    owner: NewOwner


@platform.get("/restaurants")
def restaurants(request: Request):
    """Names, owners and how many people have access. No operational record."""
    with request.app.state.db.begin() as conn:
        admin_session(conn, request, "list_restaurants")
        return conn.exec_driver_sql("""SELECT r.id, r.name, r.location, r.cuisine,
            coalesce((SELECT json_agg(u.username ORDER BY u.username) FROM restaurant_memberships m JOIN users u ON u.id=m.user_id
                      WHERE m.restaurant_id=r.id AND m.role='owner'), '[]') AS owners,
            (SELECT count(*) FROM restaurant_memberships m WHERE m.restaurant_id=r.id) AS members,
            (SELECT count(*) FROM invitations i WHERE i.restaurant_id=r.id AND i.accepted_at IS NULL AND i.revoked_at IS NULL AND i.expires_at>now()) AS open_invitations
            FROM restaurants r ORDER BY r.id""").mappings().all()


@platform.post("/restaurants", status_code=201)
def create_restaurant(body: NewRestaurant, request: Request):
    """Create a restaurant and give it an owner: an existing account (by user number) or a new one through an invitation."""
    if (body.owner.user_id is None) == (body.owner.username is None):
        raise HTTPException(422, "Give either the owner's user number or a username to invite.")
    with request.app.state.db.begin() as conn:
        s = admin_session(conn, request, "create_restaurant", name=body.name)
        if body.owner.user_id is not None and not conn.exec_driver_sql("SELECT 1 FROM users WHERE id=%s", (body.owner.user_id,)).first():
            raise HTTPException(404, "No account with that user number.")
        rid = conn.exec_driver_sql("INSERT INTO restaurants(name,location,cuisine,operating_hours) VALUES (%s,%s,%s,%s) RETURNING id",
                                   (body.name, body.location, body.cuisine, body.operating_hours)).scalar_one()
        result = {"restaurant_id": rid}
        if body.owner.user_id is not None:
            conn.exec_driver_sql("INSERT INTO restaurant_memberships VALUES (%s,%s,'owner')", (body.owner.user_id, rid))
            audit(conn, s.user_id, "assign_owner", rid, body.owner.user_id)
        else:
            result["invitation"] = invite(conn, s.user_id, rid, body.owner.username, "owner")
            audit(conn, s.user_id, "invite_owner", rid, username=body.owner.username.lower())
        return result


class OwnerInvite(Strict):
    username: str = Field(pattern=r"^[a-zA-Z0-9_.@-]{1,100}$")


@platform.post("/restaurants/{restaurant_id}/owner-invitations", status_code=201)
def invite_owner(restaurant_id: int, body: OwnerInvite, request: Request):
    with request.app.state.db.begin() as conn:
        s = admin_session(conn, request, "invite_owner", restaurant_id=restaurant_id, username=body.username.lower())
        if not conn.exec_driver_sql("SELECT 1 FROM restaurants WHERE id=%s", (restaurant_id,)).first():
            raise HTTPException(404, "No such restaurant.")
        return invite(conn, s.user_id, restaurant_id, body.username, "owner")


@platform.get("/requests")
def pending_requests(request: Request):
    with request.app.state.db.begin() as conn:
        admin_session(conn, request, "list_requests")
        return conn.exec_driver_sql("""SELECT q.id, q.name, q.location, q.cuisine, q.operating_hours, q.status, q.created_at, q.decided_at, q.note,
            q.restaurant_id, q.user_id, u.username FROM restaurant_requests q JOIN users u ON u.id=q.user_id
            ORDER BY (q.status='pending') DESC, q.id DESC LIMIT 200""").mappings().all()


class Decision(Strict):
    decision: Literal["approve", "reject"]
    note: str = Field(default="", max_length=500)


@platform.post("/requests/{request_id}")
def decide(request_id: int, body: Decision, request: Request):
    """Approving creates the restaurant with the requester as its owner. Either way the decision is recorded."""
    with request.app.state.db.begin() as conn:
        s = admin_session(conn, request, f"{body.decision}_request", request_id=request_id)
        q = conn.exec_driver_sql("SELECT * FROM restaurant_requests WHERE id=%s FOR UPDATE", (request_id,)).mappings().first()
        if q is None:
            raise HTTPException(404, "No such request.")
        if q["status"] != "pending":
            raise HTTPException(409, f"This request was already {q['status']}.")
        rid = None
        if body.decision == "approve":
            rid = conn.exec_driver_sql("INSERT INTO restaurants(name,location,cuisine,operating_hours) VALUES (%s,%s,%s,%s) RETURNING id",
                                       (q["name"], q["location"], q["cuisine"], q["operating_hours"])).scalar_one()
            conn.exec_driver_sql("INSERT INTO restaurant_memberships VALUES (%s,%s,'owner')", (q["user_id"], rid))
            audit(conn, s.user_id, "assign_owner", rid, q["user_id"], request_id=request_id)
        conn.exec_driver_sql("""UPDATE restaurant_requests SET status=%s, decided_by=%s, decided_at=now(), note=%s, restaurant_id=%s WHERE id=%s""",
                             ("approved" if body.decision == "approve" else "rejected", s.user_id, body.note or None, rid, request_id))
        return {"status": "approved" if rid else "rejected", "restaurant_id": rid}


@platform.get("/audit")
def audit_log(request: Request):
    with request.app.state.db.begin() as conn:
        admin_session(conn, request, "read_audit")
        return conn.exec_driver_sql("""SELECT a.id, a.action, a.restaurant_id, a.detail, a.recorded_at, u.username AS actor, v.username AS subject
            FROM platform_audit a LEFT JOIN users u ON u.id=a.actor LEFT JOIN users v ON v.id=a.subject_user ORDER BY a.id DESC LIMIT 300""").mappings().all()


# Restaurant requests, from any signed-in account


@requests_router.post("", status_code=202)
def request_restaurant(body: Profile, request: Request):
    """Ask for a new restaurant. Nothing is created until a platform administrator approves it."""
    with request.app.state.db.begin() as conn:
        s = session(conn, request)
        if conn.exec_driver_sql("SELECT 1 FROM restaurant_requests WHERE user_id=%s AND status='pending'", (s.user_id,)).first():
            raise HTTPException(409, "You already have a request waiting for approval.")
        rid = conn.exec_driver_sql("""INSERT INTO restaurant_requests(user_id,name,location,cuisine,operating_hours) VALUES (%s,%s,%s,%s,%s) RETURNING id""",
                                   (s.user_id, body.name, body.location, body.cuisine, body.operating_hours)).scalar_one()
        return {"request_id": rid, "status": "pending"}


@requests_router.get("/requests")
def my_requests(request: Request):
    with request.app.state.db.connect() as conn:
        s = session(conn, request)
        return conn.exec_driver_sql("""SELECT id, name, status, created_at, decided_at, note, restaurant_id FROM restaurant_requests
            WHERE user_id=%s ORDER BY id DESC LIMIT 20""", (s.user_id,)).mappings().all()


# Invitations: owners invite staff to their own restaurant; anyone holding a token can accept it


class StaffInvite(Strict):
    username: str = Field(pattern=r"^[a-zA-Z0-9_.@-]{1,100}$")
    role: Literal["manager", "kitchen_staff", "service_staff"]


def owner_session(conn, request):
    s = session(conn, request)
    if s.role != "owner":
        raise HTTPException(403, "Owner permission required.")
    return s


@invites.post("", status_code=201)
def invite_staff(body: StaffInvite, request: Request):
    with request.app.state.db.begin() as conn:
        s = owner_session(conn, request)
        return invite(conn, s.user_id, s.restaurant_id, body.username, body.role)


@invites.get("")
def open_invitations(request: Request):
    with request.app.state.db.connect() as conn:
        s = owner_session(conn, request)
        return conn.exec_driver_sql("""SELECT id, username, role, created_at, expires_at, accepted_at, revoked_at FROM invitations
            WHERE restaurant_id=%s ORDER BY id DESC LIMIT 100""", (s.restaurant_id,)).mappings().all()


@invites.delete("/{invitation_id}")
def revoke_invitation(invitation_id: int, request: Request):
    with request.app.state.db.begin() as conn:
        s = owner_session(conn, request)
        done = conn.exec_driver_sql("""UPDATE invitations SET revoked_at=now() WHERE id=%s AND restaurant_id=%s AND role<>'owner'
            AND accepted_at IS NULL AND revoked_at IS NULL RETURNING id""", (invitation_id, s.restaurant_id)).scalar()
        if done is None:
            raise HTTPException(404, "No open invitation with that number.")
        return {"revoked": done}


class Token(Strict):
    token: str = Field(pattern=r"^[A-Za-z0-9_-]{43}$")


class Acceptance(Token):
    password: SecretStr = Field(min_length=1, max_length=256)


def open_invitation(conn, token, lock=False):
    row = conn.exec_driver_sql(f"""SELECT i.id, i.restaurant_id, i.role, i.username, i.expires_at, r.name AS restaurant FROM invitations i
        JOIN restaurants r ON r.id=i.restaurant_id WHERE token_hash=%s AND accepted_at IS NULL AND revoked_at IS NULL AND expires_at>now()
        {'FOR UPDATE OF i' if lock else ''}""", (hashlib.sha256(token.encode()).hexdigest(),)).mappings().first()
    if row is None:
        raise HTTPException(404, "This invitation link is not valid. It may have expired or been used already.")
    return row


@invites.post("/inspect")
def inspect_invitation(body: Token, request: Request):
    """What an invitation is for, so the activation page can say it. Needs the token itself; tokens are never listed."""
    require_csrf(request)
    with request.app.state.db.connect() as conn:
        row = open_invitation(conn, body.token)
        exists = conn.exec_driver_sql("SELECT 1 FROM users WHERE username=%s", (row["username"],)).first() is not None
        return {"restaurant": row["restaurant"], "role": row["role"], "username": row["username"], "expires_at": row["expires_at"], "existing_account": exists}


@invites.post("/accept")
def accept_invitation(body: Acceptance, request: Request):
    """Activate an account (a new one gets the password chosen here; an existing one must give its current password) and join the restaurant."""
    require_csrf(request)
    with request.app.state.db.begin() as conn:
        row = open_invitation(conn, body.token, lock=True)
        user = conn.exec_driver_sql("SELECT id, password_hash FROM users WHERE username=%s", (row["username"],)).first()
        if user is None:
            uid = new_user(conn, Credentials(username=row["username"], password=body.password))
        else:
            try:
                hasher.verify(user.password_hash, body.password.get_secret_value())
            except Exception:
                raise HTTPException(403, "That account already exists. Enter its current password to accept.") from None
            uid = user.id
        if conn.exec_driver_sql("SELECT 1 FROM restaurant_memberships WHERE user_id=%s AND restaurant_id=%s", (uid, row["restaurant_id"])).first():
            raise HTTPException(409, "This account already has access to that restaurant.")
        conn.exec_driver_sql("INSERT INTO restaurant_memberships VALUES (%s,%s,%s)", (uid, row["restaurant_id"], row["role"]))
        conn.exec_driver_sql("UPDATE invitations SET accepted_at=now(), accepted_by=%s WHERE id=%s", (uid, row["id"]))
        if row["role"] == "owner":
            audit(conn, uid, "owner_activated", row["restaurant_id"], uid, invitation_id=row["id"])
        return {"username": row["username"], "restaurant": row["restaurant"], "role": row["role"]}


# Terminal-only administrator creation


def create_admin(conn, credentials):
    """A new account that is a platform administrator. Refuses an existing username: accounts are never promoted."""
    if conn.exec_driver_sql("SELECT 1 FROM users WHERE username=%s", (credentials.username.lower(),)).first():
        raise ValueError("That username exists. Administrators are always new, dedicated accounts.")
    uid = new_user(conn, credentials)
    conn.exec_driver_sql("INSERT INTO platform_admins(user_id,granted_via) VALUES (%s,'console')", (uid,))
    audit(conn, None, "admin_created", subject_user=uid, via="console")
    return uid


def reset_admin_password(conn, credentials):
    """Give an existing platform administrator a new password and end all of that account's sessions.
    For a lost or exposed administrator password; other accounts change theirs in Settings. Recorded in the audit log."""
    uid = conn.exec_driver_sql("""SELECT u.id FROM users u JOIN platform_admins a ON a.user_id=u.id WHERE u.username=%s FOR UPDATE OF u""",
                               (credentials.username.lower(),)).scalar()
    if uid is None:
        raise ValueError("No platform administrator has that username.")
    password = credentials.password.get_secret_value()
    if len(password) < 12:
        raise ValueError("Use at least 12 characters.")
    conn.exec_driver_sql("UPDATE users SET password_hash=%s WHERE id=%s", (hasher.hash(password), uid))
    ended = conn.exec_driver_sql("DELETE FROM auth_sessions WHERE user_id=%s", (uid,)).rowcount
    audit(conn, None, "admin_password_reset", subject_user=uid, via="console", sessions_ended=ended)
    return ended


COMMANDS = {"create-admin": ("New administrator username: ", create_admin), "reset-admin-password": ("Administrator username: ", reset_admin_password)}

if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in COMMANDS:
        raise SystemExit("Usage: python -m app.platform create-admin | reset-admin-password")
    if not sys.stdin.isatty():
        raise SystemExit("Run this from an interactive terminal.")
    prompt, action = COMMANDS[sys.argv[1]]
    try:  # on Windows an empty input (NUL) also counts as a terminal; it then ends here, before anything is changed
        name = input(prompt).strip()
        typed = getpass("Password (12 or more characters; leave empty to generate one): ")
    except EOFError:
        raise SystemExit("Run this from an interactive terminal.") from None
    password = typed or secrets.token_urlsafe(18)
    try:
        with database_engine().begin() as connection:
            result = action(connection, Credentials(username=name, password=password))
    except (ValueError, HTTPException) as exc:
        raise SystemExit(exc.detail if isinstance(exc, HTTPException) else str(exc)) from None
    done = "Administrator created." if action is create_admin else f"Password reset; {result} session(s) ended."
    print(done + ("" if typed else f" Generated password, shown once: {password}"))
