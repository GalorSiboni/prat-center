from typing import Literal

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field, field_validator

from .auth import ADMIN_COOKIE, hash_password, require_origin, require_session
from .db import audit, connect
from .delivery import usage_summary
from .i18n import http_error

router = APIRouter(prefix="/api")
EMAIL_PATTERN = r"^[^\s@<>]+@[^\s@<>.]+(?:\.[^\s@<>.]+)+$"


class Signup(BaseModel):
    email: str = Field(max_length=254, pattern=EMAIL_PATTERN)
    password: str = Field(min_length=12, max_length=128)

    @field_validator("email", mode="before")
    @classmethod
    def normalize_email(cls, value):
        return value.strip().lower() if isinstance(value, str) else value


class AccountDecision(BaseModel):
    role: Literal["viewer", "creator", "declined"]


class DeliverySettings(BaseModel):
    alert_email: str = Field(max_length=254, pattern=r"^$|" + EMAIL_PATTERN)


@router.post("/auth/signup", status_code=202)
def signup(body: Signup, request: Request):
    require_origin(request)
    with connect() as db:
        db.execute("""
            INSERT INTO admins (username, password_hash, role) VALUES (%s, %s, 'pending')
            ON CONFLICT (username) DO NOTHING
        """, (body.email, hash_password(body.password)))
    return {"ok": True}


@router.get("/admin/accounts")
def list_accounts(request: Request):
    with connect() as db:
        require_session(db, request, ADMIN_COOKIE)
        return db.execute("""
            SELECT id, username AS email, role FROM admins
            WHERE role IN ('pending', 'viewer', 'creator') ORDER BY username
        """).fetchall()


@router.patch("/admin/accounts/{account_id}")
def update_account(account_id: int, body: AccountDecision, request: Request):
    with connect() as db:
        admin = require_session(db, request, ADMIN_COOKIE, write=True)
        if not 0 < account_id < 2**63:
            raise http_error(404, "accounts.account_not_found")
        account = db.execute("""
            SELECT role FROM admins
            WHERE id = %s AND role IN ('pending', 'viewer', 'creator') FOR UPDATE
        """, (account_id,)).fetchone()
        if not account:
            raise http_error(404, "accounts.account_not_found")
        pending = account["role"] == "pending"
        if body.role == "declined" and not pending:
            raise http_error(409, "accounts.not_pending")
        db.execute("UPDATE admins SET role = %s WHERE id = %s", (body.role, account_id))
        action = "account_declined" if body.role == "declined" else (
            "account_approved" if pending else "account_role_changed"
        )
        audit(db, "admin", admin["admin_id"], action, account_id)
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
