from base64 import b64decode
from binascii import Error as Base64Error
from typing import Literal

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel, Field

from .i18n import http_error
from .auth import ADMIN_COOKIE, require_session
from .config import enabled
from .db import audit, connect
from .logo_storage import load_logo, logo_digest, save_logo

router = APIRouter()
MAX_LOGO_BYTES = 1024 * 1024


class BrandingUpdate(BaseModel):
    name: str = Field(max_length=60)
    logo_action: Literal["keep", "remove", "replace"] = "keep"
    logo: str | None = Field(default=None, max_length=4 * ((MAX_LOGO_BYTES + 2) // 3))
    background_action: Literal["keep", "remove", "replace"] = "keep"
    background_logo: str | None = Field(default=None, max_length=4 * ((MAX_LOGO_BYTES + 2) // 3))


def decode_logo(encoded):
    try:
        logo = b64decode(encoded or "", validate=True)
    except (ValueError, Base64Error):
        logo = b""
    if len(logo) > MAX_LOGO_BYTES:
        raise http_error(422, "errors.logo_too_large")
    if logo.startswith(b"\x89PNG\r\n\x1a\n") and logo.endswith(b"IEND\xaeB\x60\x82"):
        return logo, "image/png"
    if logo.startswith(b"\xff\xd8\xff") and logo.endswith(b"\xff\xd9"):
        return logo, "image/jpeg"
    raise http_error(422, "errors.invalid_logo")


def branding(db):
    return db.execute("""
        SELECT name, (logo_data IS NOT NULL OR (NOT %s AND logo_key IS NOT NULL)) AS has_logo,
               logo_key AS logo_revision, md5(background_logo_data) AS background_revision
        FROM workspace_branding WHERE id
    """, (enabled("BRANDING_IN_DATABASE"),)).fetchone()


@router.get("/api/branding")
def read_branding():
    with connect() as db:
        return branding(db)


@router.get("/api/branding/logo")
def read_logo():
    with connect() as db:
        row = db.execute("SELECT logo_key, logo_type, logo_data FROM workspace_branding WHERE id").fetchone()
    if row["logo_key"] is None:
        raise http_error(404, "errors.logo_absent")
    data = row["logo_data"]
    try:
        if data is None:
            if enabled("BRANDING_IN_DATABASE"):
                raise FileNotFoundError
            data = load_logo(row["logo_key"])
    except FileNotFoundError:
        raise http_error(404, "errors.logo_file_missing") from None
    except OSError:
        raise http_error(500, "errors.logo_read_failed") from None
    return Response(data, media_type=row["logo_type"],
                    headers={"X-Content-Type-Options": "nosniff"})


@router.get("/api/branding/background")
def read_background():
    with connect() as db:
        row = db.execute("""
            SELECT background_logo_data, background_logo_type FROM workspace_branding WHERE id
        """).fetchone()
    if row["background_logo_data"] is None:
        raise http_error(404, "errors.logo_absent")
    return Response(row["background_logo_data"], media_type=row["background_logo_type"],
                    headers={"X-Content-Type-Options": "nosniff"})


@router.put("/api/admin/branding")
def update_branding(body: BrandingUpdate, request: Request):
    with connect() as db:
        admin = require_session(db, request, ADMIN_COOKIE, write=True)
        if "\x00" in body.name:
            raise http_error(422, "errors.invalid_name")
        if body.background_action != "keep":
            background, media_type = (decode_logo(body.background_logo)
                                      if body.background_action == "replace" else (None, None))
            db.execute("""
                UPDATE workspace_branding SET background_logo_data = %s, background_logo_type = %s WHERE id
            """, (background, media_type))
        if body.logo_action == "keep":
            db.execute("UPDATE workspace_branding SET name = %s WHERE id", (body.name.strip(),))
        else:
            logo, logo_type = decode_logo(body.logo) if body.logo_action == "replace" else (None, None)
            store_in_database = enabled("BRANDING_IN_DATABASE")
            key = None
            try:
                if logo is not None:
                    key = logo_digest(logo) if store_in_database else save_logo(logo)
            except OSError:
                raise http_error(500, "errors.logo_write_failed") from None
            db.execute("""
                UPDATE workspace_branding SET name = %s, logo_key = %s, logo_type = %s, logo_data = %s WHERE id
            """, (body.name.strip(), key, logo_type, logo if store_in_database else None))
        audit(db, "admin", admin["admin_id"], "branding_updated", 1)
        return branding(db)
