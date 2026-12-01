import os
import secrets
from typing import Literal

from argon2.exceptions import VerificationError
from fastapi import APIRouter, Request
from pydantic import BaseModel, Field, field_validator

from .auth import ADMIN_COOKIE, digest, hash_password, require_origin, require_session, verify_password
from .db import audit, connect
from .delivery import mail_configured, reserve_email, send_email, usage_summary
from .i18n import http_error, t

router = APIRouter(prefix="/api")
EMAIL_PATTERN = r"^[^\s@<>]+@[^\s@<>.]+(?:\.[^\s@<>.]+)+$"


class Signup(BaseModel):
    email: str = Field(max_length=254, pattern=EMAIL_PATTERN)
    password: str = Field(min_length=12, max_length=128)

    @field_validator("email", mode="before")
    @classmethod
    def normalize_email(cls, value):
        return value.strip().lower() if isinstance(value, str) else value


class Verification(BaseModel):
    token: str = Field(pattern=r"^[A-Za-z0-9_-]{43}$")


class Approval(BaseModel):
    role: Literal["viewer", "creator"]


class DeliverySettings(BaseModel):
    alert_email: str = Field(max_length=254, pattern=r"^$|" + EMAIL_PATTERN)


def issue_verification(db, account_id):
    token = secrets.token_urlsafe(32)
    db.execute("""
        UPDATE admins SET email_token_hash = %s, email_token_expires = now() + interval '24 hours',
                          verification_sent_at = now() WHERE id = %s
    """, (digest(token), account_id))
    return token


def deliver_verification(email, token):
    link = os.environ["APP_ORIGIN"] + "/verify-email#token=" + token
    if not send_email(email, t("accounts.verification_subject"),
                      t("accounts.verification_body", link=link)):
        raise http_error(503, "accounts.email_failed")


@router.post("/auth/signup", status_code=202)
def signup(body: Signup, request: Request):
    require_origin(request)
    if not mail_configured():
        raise http_error(503, "accounts.email_unavailable")
    with connect() as db:
        db.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 461210))", (body.email,))
        account = db.execute("""
            SELECT id, role, password_hash, verified_at,
                   verification_sent_at > now() - interval '5 minutes' AS recently_attempted
            FROM admins WHERE username = %s FOR UPDATE
        """, (body.email,)).fetchone()
        if account:
            try:
                verify_password(account["password_hash"], body.password)
            except VerificationError:
                return {"ok": True}
            if account["role"] != "pending" or account["verified_at"]:
                raise http_error(409, "accounts.already_verified")
            if account["recently_attempted"]:
                raise http_error(429, "accounts.email_retry_later")
        if not reserve_email(db):
            raise http_error(429, "accounts.email_quota")
        if not account:
            account = db.execute("""
                INSERT INTO admins (username, password_hash, role) VALUES (%s, %s, 'pending')
                RETURNING id
            """, (body.email, hash_password(body.password))).fetchone()
        token = issue_verification(db, account["id"])
    deliver_verification(body.email, token)
    return {"ok": True}


@router.post("/auth/verify")
def verify_email(body: Verification, request: Request):
    require_origin(request)
    with connect() as db:
        account = db.execute("""
            UPDATE admins SET verified_at = now(), email_token_hash = NULL, email_token_expires = NULL
            WHERE email_token_hash = %s AND email_token_expires > now() AND verified_at IS NULL
            RETURNING id
        """, (digest(body.token),)).fetchone()
        if not account:
            raise http_error(422, "accounts.invalid_verification")
    return {"ok": True}


@router.get("/admin/accounts")
def list_accounts(request: Request):
    with connect() as db:
        require_session(db, request, ADMIN_COOKIE)
        return db.execute("""
            SELECT id, username AS email, role, verified_at FROM admins
            WHERE role <> 'admin' ORDER BY role = 'pending' DESC, username
        """).fetchall()


@router.patch("/admin/accounts/{account_id}")
def approve_account(account_id: int, body: Approval, request: Request):
    with connect() as db:
        admin = require_session(db, request, ADMIN_COOKIE, write=True)
        if not 0 < account_id < 2**63:
            raise http_error(404, "accounts.account_not_found")
        account = db.execute("""
            UPDATE admins SET role = %s
            WHERE id = %s AND role <> 'admin' AND verified_at IS NOT NULL
            RETURNING id
        """, (body.role, account_id)).fetchone()
        if not account:
            raise http_error(409, "accounts.must_verify")
        audit(db, "admin", admin["admin_id"], "account_role_changed", account_id)
    return {"ok": True}


@router.post("/admin/accounts/{account_id}/verification")
def resend_verification(account_id: int, request: Request):
    with connect() as db:
        admin = require_session(db, request, ADMIN_COOKIE, write=True)
        if not 0 < account_id < 2**63:
            raise http_error(404, "accounts.account_not_found")
        account = db.execute("""
            SELECT username, verified_at,
                   verification_sent_at > now() - interval '5 minutes' AS recently_attempted
            FROM admins WHERE id = %s AND role = 'pending' FOR UPDATE
        """, (account_id,)).fetchone()
        if not account:
            raise http_error(404, "accounts.account_not_found")
        if account["verified_at"]:
            raise http_error(409, "accounts.already_verified")
        if account["recently_attempted"]:
            raise http_error(429, "accounts.email_retry_later")
        if not mail_configured():
            raise http_error(503, "accounts.email_unavailable")
        if not reserve_email(db):
            raise http_error(429, "accounts.email_quota")
        token = issue_verification(db, account_id)
        audit(db, "admin", admin["admin_id"], "account_verification_requested", account_id)
    deliver_verification(account["username"], token)
    return {"ok": True}


@router.get("/admin/delivery")
def delivery_settings(request: Request):
    with connect() as db:
        require_session(db, request, ADMIN_COOKIE)
        settings = db.execute("SELECT alert_email FROM workspace_branding WHERE id").fetchone()
        return {**settings, **usage_summary(db)}


@router.put("/admin/delivery")
def update_delivery_settings(body: DeliverySettings, request: Request):
    with connect() as db:
        admin = require_session(db, request, ADMIN_COOKIE, write=True)
        db.execute("UPDATE workspace_branding SET alert_email = %s WHERE id", (body.alert_email,))
        audit(db, "admin", admin["admin_id"], "delivery_settings_changed", 1)
    return {"ok": True}
