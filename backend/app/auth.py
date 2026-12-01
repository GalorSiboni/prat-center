import hashlib
import os
import secrets
from threading import BoundedSemaphore

from argon2 import PasswordHasher
from fastapi import Request, Response

from .i18n import http_error
from .config import enabled

ADMIN_COOKIE = "prat_admin"
SIMULATOR_COOKIE = "prat_simulator"
HASHER = PasswordHasher()
DUMMY_HASH = HASHER.hash(secrets.token_hex(32))
PASSWORD_SLOTS = BoundedSemaphore(3)
ROLE_ACCESS = {"admin": {"admin"}, "create": {"admin", "creator"}, "view": {"admin", "creator", "viewer"}}


def hash_password(password):
    with PASSWORD_SLOTS:
        return HASHER.hash(password)


def verify_password(password_hash, password):
    with PASSWORD_SLOTS:
        return HASHER.verify(password_hash, password)


def require_origin(request):
    if request.headers.get("origin") != os.getenv("APP_ORIGIN", "http://127.0.0.1:5173"):
        raise http_error(403, "errors.forbidden")


def digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


def create_session(db, request, response: Response, cookie, *, admin_id=None, link_id=None):
    old_token = request.cookies.get(cookie)
    if old_token:
        db.execute("DELETE FROM sessions WHERE token_hash = %s", (digest(old_token),))
    token = secrets.token_urlsafe(32)
    csrf = secrets.token_urlsafe(32)
    db.execute(
        """INSERT INTO sessions (token_hash, csrf, admin_id, link_id, expires_at)
           VALUES (%s, %s, %s, %s, now() + interval '8 hours')""",
        (digest(token), csrf, admin_id, link_id),
    )
    response.set_cookie(cookie, token, max_age=8 * 3600, httponly=True, samesite="strict",
                        secure=enabled("COOKIE_SECURE"), path="/api")
    return {"csrf": csrf}


def require_session(db, request: Request, cookie, *, write=False, access="admin"):
    token = request.cookies.get(cookie)
    if not token:
        raise http_error(401, "errors.authentication_required")
    session = db.execute("""
        SELECT s.*, a.role FROM sessions s LEFT JOIN admins a ON a.id = s.admin_id
        WHERE s.token_hash = %s AND s.expires_at > now()
    """, (digest(token),)).fetchone()
    identity = "admin_id" if cookie == ADMIN_COOKIE else "link_id"
    if not session or session[identity] is None:
        raise http_error(401, "errors.authentication_required")
    if cookie == ADMIN_COOKIE:
        role = session["role"]
        if role not in ROLE_ACCESS[access]:
            raise http_error(403, "errors.forbidden")
    if write:
        require_origin(request)
        if not secrets.compare_digest(request.headers.get("x-csrf-token", "").encode(),
                                       session["csrf"].encode()):
            raise http_error(403, "errors.forbidden")
    return session


def simulator_actor(db, session):
    actor = db.execute(
        """SELECT a.id AS account_id, a.person_id, p.name, l.id AS link_id
           FROM phone_links l JOIN requester_accounts a ON a.id = l.account_id
           JOIN people p ON p.id = a.person_id
           WHERE l.id = %s AND l.active AND l.approved AND l.test_only""", (session["link_id"],)
    ).fetchone()
    if not actor:
        raise http_error(401, "errors.choose_test_phone")
    return actor
