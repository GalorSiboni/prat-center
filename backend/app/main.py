import secrets
from typing import Annotated, Literal

from argon2.exceptions import VerificationError
from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from psycopg import Error, errors
from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field, StringConstraints

from .i18n import LocalizedHTTPError, http_error, t
from . import bot
from .accounts import router as accounts_router
from .auth import (
    ADMIN_COOKIE, SIMULATOR_COOKIE, DUMMY_HASH, create_session, digest, require_origin,
    require_session, simulator_actor, verify_password,
)
from .branding import router as branding_router
from .config import enabled
from .db import audit, connect
from .forms import validate_answers
from .workspace import REQUESTS, Status, router as workspace_router

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

app.include_router(workspace_router)
app.include_router(branding_router)
app.include_router(accounts_router)
TRANSITIONS = {
    "pending_review": {"open", "in_progress", "waiting_for_info", "resolved", "cancelled"},
    "open": {"in_progress", "waiting_for_info", "resolved", "cancelled"},
    "in_progress": {"waiting_for_info", "resolved", "cancelled"},
    "waiting_for_info": {"in_progress", "resolved", "cancelled"},
    "resolved": {"open"},
    "cancelled": {"open"},
}

class Login(BaseModel):
    username: str = Field(min_length=1, max_length=100)
    password: str = Field(min_length=1, max_length=256)


class StatusChange(BaseModel):
    expected_status: Status
    status: Status
    answers: dict[str, str | bool | None] | None = Field(default=None, max_length=40)


class Identity(BaseModel):
    link_id: int = Field(gt=0, lt=2**63)


ChatName = Annotated[str, StringConstraints(
    strip_whitespace=True, min_length=1, max_length=60, pattern=r"^[^\x00-\x1f\x7f]+$",
)]


class ChatIdentity(BaseModel):
    first_name: ChatName
    last_name: ChatName
    phone: Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^\+?[0-9][0-9 -]{6,17}$")]
    personal_number: Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^[0-9]{1,20}$")]


class Action(BaseModel):
    action: Literal["menu", "start", "lookup", "select", "answer", "confirm", "submit", "reference"]
    revision: int = Field(ge=0)
    value: Annotated[str, Field(max_length=2000)] | bool | int | None = None
    message: str | None = Field(default=None, max_length=2000)


@app.middleware("http")
async def prevent_caching(request, call_next):
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    return response


def error_response(status, code):
    return JSONResponse({"detail": t(code), "code": code}, status_code=status)


@app.exception_handler(LocalizedHTTPError)
async def localized_error(request, error):
    return JSONResponse({"detail": error.detail, "code": error.code}, status_code=error.status_code)


@app.exception_handler(RequestValidationError)
async def invalid_input(request, error):
    return error_response(422, "errors.invalid_input")


@app.exception_handler(bot.BotError)
async def invalid_action(request, error):
    body = {"detail": error.message}
    if error.code:
        body["code"] = error.code
    return JSONResponse(body, status_code=error.status)


@app.exception_handler(Error)
async def database_error(request, error):
    if isinstance(error, errors.UniqueViolation) and error.diag.constraint_name == "active_request_per_type":
        return error_response(409, "errors.active_request_exists")
    return error_response(500, "errors.server")


@app.post("/api/auth/login")
def login(body: Login, request: Request, response: Response):
    require_origin(request)
    with connect() as db:
        admin = db.execute(
            "SELECT id, password_hash, role FROM admins WHERE username IN (%s, %s) ORDER BY username = %s DESC LIMIT 1",
            (body.username.strip(), body.username.strip().lower(), body.username.strip())
        ).fetchone()
        try:
            verify_password(admin["password_hash"] if admin else DUMMY_HASH, body.password)
        except VerificationError:
            raise http_error(401, "errors.invalid_credentials") from None
        if not admin or (enabled("COOKIE_SECURE") and len(body.password) < 12):
            raise http_error(401, "errors.invalid_credentials")
        if admin["role"] == "pending":
            raise http_error(403, "accounts.pending")
        if admin["role"] == "declined":
            raise http_error(403, "accounts.declined")
        return {**create_session(db, request, response, ADMIN_COOKIE, admin_id=admin["id"]),
                "role": admin["role"]}


@app.get("/api/auth/session")
def admin_session(request: Request):
    with connect() as db:
        session = require_session(db, request, ADMIN_COOKIE, access="view")
        return {"csrf": session["csrf"], "role": session["role"]}


@app.post("/api/auth/logout")
def logout(request: Request, response: Response):
    with connect() as db:
        session = require_session(db, request, ADMIN_COOKIE, write=True, access="view")
        db.execute("DELETE FROM sessions WHERE token_hash = %s", (session["token_hash"],))
    response.delete_cookie(ADMIN_COOKIE, path="/api", httponly=True, samesite="strict",
                           secure=enabled("COOKIE_SECURE"))
    return {"ok": True}


def get_request(db, request_id, *, lock=False):
    if not 0 < request_id < 2**63:
        raise http_error(404, "errors.request_not_found")
    query = """SELECT id, status, event_type_id, form_version_id, intake_message, answers
               FROM requests WHERE id = %s AND NOT deleted FOR UPDATE""" if lock else (
        REQUESTS + " WHERE r.id = %s"
    )
    row = db.execute(query, (request_id,)).fetchone()
    if not row:
        raise http_error(404, "errors.request_not_found")
    return row


def requires_review(status, intake_message, answers):
    return status == "pending_review" or (
        status == "cancelled" and intake_message is not None and not answers
    )


@app.get("/api/admin/requests/{request_id}")
def request_detail(request_id: int, request: Request):
    with connect() as db:
        db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        session = require_session(db, request, ADMIN_COOKIE, access="view")
        row = get_request(db, request_id)
        form = db.execute(
            """SELECT r.answers, r.intake_message, f.definition, f.version, e.deleted, a.chat_phone, a.personal_number
               FROM requests r LEFT JOIN requester_accounts a ON a.id = r.requester_id
               JOIN event_types e ON e.id = r.event_type_id
               JOIN form_versions f ON f.id = r.form_version_id WHERE r.id = %s""", (request_id,)
        ).fetchone()
        history = db.execute(
            """SELECT a.action, a.occurred_at, a.old_status, a.new_status,
                      x.username AS actor_name
               FROM audit_events a LEFT JOIN admins x ON a.actor_type IN ('admin', 'user') AND x.id = a.actor_id
               WHERE a.target_id = %s AND a.action IN ('request_created', 'status_changed')
               ORDER BY a.id DESC""", (request_id,)
        ).fetchall()
        allowed = [status for status in TRANSITIONS if status in TRANSITIONS[row["status"]]
                   and (status != "open" or not form["deleted"])]
        review = requires_review(row["status"], form["intake_message"], form["answers"])
        answers = bot.labeled_answers(form["definition"], form["answers"])
        if form["intake_message"] is not None:
            answers.insert(0, {"label": t("chat.request_content"), "kind": "long_text", "value": form["intake_message"]})
        return {**row, "version": form["version"], "history": history, "allowed_statuses": allowed,
                "answers": answers,
                "chat_phone": form["chat_phone"] if session["role"] != "viewer" else None,
                "personal_number": form["personal_number"] if session["role"] != "viewer" else None,
                "review_fields": form["definition"] if review else None}


@app.delete("/api/admin/requests/{request_id}")
def delete_request(request_id: int, request: Request):
    with connect() as db:
        admin = require_session(db, request, ADMIN_COOKIE, write=True)
        row = get_request(db, request_id, lock=True)
        db.execute("UPDATE requests SET deleted = true, updated_at = now() WHERE id = %s", (request_id,))
        audit(db, "admin", admin["admin_id"], "request_deleted", request_id,
              event_type_id=row["event_type_id"])
    return {"ok": True}


@app.patch("/api/admin/requests/{request_id}/status")
def change_status(request_id: int, body: StatusChange, request: Request):
    with connect() as db:
        admin = require_session(db, request, ADMIN_COOKIE, write=True)
        if body.status == "open" and 0 < request_id < 2**63:
            event = db.execute("""
                SELECT e.deleted FROM event_types e JOIN requests r ON r.event_type_id = e.id
                WHERE r.id = %s AND NOT r.deleted FOR SHARE OF e
            """, (request_id,)).fetchone()
            if event and event["deleted"]:
                raise http_error(409, "errors.deleted_event_reopen")
        row = get_request(db, request_id, lock=True)
        current = row["status"]
        if current != body.expected_status:
            raise http_error(409, "errors.request_status_changed")
        if body.status not in TRANSITIONS[current]:
            raise http_error(422, "errors.invalid_status_transition")
        review_required = requires_review(current, row["intake_message"], row["answers"])
        answers = row["answers"]
        if review_required and body.status != "cancelled":
            if body.answers is None:
                raise http_error(422, "errors.review_answers_required")
            definition = db.execute("SELECT definition FROM form_versions WHERE id = %s",
                                    (row["form_version_id"],)).fetchone()["definition"]
            try:
                answers = validate_answers(definition, body.answers)
            except ValueError as error:
                raise HTTPException(422, str(error)) from error
        elif body.answers is not None:
            raise http_error(422, "errors.answers_only_during_review")
        db.execute("UPDATE requests SET status = %s, answers = %s, updated_at = now() WHERE id = %s",
                   (body.status, Jsonb(answers), request_id))
        audit(db, "admin", admin["admin_id"], "status_changed", request_id, current, body.status,
              event_type_id=row["event_type_id"])
    return {"ok": True}


@app.get("/api/health")
def health():
    return {"ok": True}


CHAT_COOKIE = "prat_chat"
CHAT_COOKIE_AGE = 365 * 24 * 3600


def chat_actor(db, request):
    token = request.cookies.get(CHAT_COOKIE)
    if not token:
        return None
    return db.execute("""
        SELECT id AS account_id, person_id, personal_number
        FROM requester_accounts WHERE chat_token_hash = %s
    """, (digest(token),)).fetchone()


@app.get("/api/chat/conversation")
def web_chat(request: Request):
    with connect() as db:
        actor = chat_actor(db, request)
        if not actor or actor["personal_number"] is None:
            return {"step": "identify", "revision": 0}
        return bot.view(db, actor["account_id"])


@app.post("/api/chat/identity")
def identify_chat(body: ChatIdentity, request: Request, response: Response):
    require_origin(request)
    name = f"{body.first_name} {body.last_name}"
    phone = body.phone.replace(" ", "").replace("-", "")
    if not 7 <= len(phone.lstrip("+")) <= 15:
        raise http_error(422, "errors.invalid_input")
    with connect() as db:
        actor = chat_actor(db, request)
        if actor:
            updated = db.execute("""
                UPDATE requester_accounts SET chat_phone = %s, personal_number = %s
                WHERE id = %s AND personal_number IS NULL RETURNING person_id
            """, (phone, body.personal_number, actor["account_id"])).fetchone()
            if updated:
                db.execute("UPDATE people SET name = %s WHERE id = %s", (name, updated["person_id"]))
            account_id = actor["account_id"]
        else:
            token = secrets.token_urlsafe(32)
            person = db.execute("INSERT INTO people (name) VALUES (%s) RETURNING id", (name,)).fetchone()
            account = db.execute("""
                INSERT INTO requester_accounts (person_id, chat_token_hash, chat_phone, personal_number)
                VALUES (%s, %s, %s, %s) RETURNING id
            """, (person["id"], digest(token), phone, body.personal_number)).fetchone()
            account_id = account["id"]
            response.set_cookie(CHAT_COOKIE, token, max_age=CHAT_COOKIE_AGE, httponly=True,
                                samesite="strict", secure=enabled("COOKIE_SECURE"), path="/api/chat")
        return bot.view(db, account_id)


@app.post("/api/chat/actions")
def web_chat_action(body: Action, request: Request):
    require_origin(request)
    with connect() as db:
        actor = chat_actor(db, request)
        if not actor or actor["personal_number"] is None:
            raise http_error(403, "chat.identify")
        return bot.apply(db, actor, body.action, body.revision, body.value, body.message)


if enabled("SIMULATOR_ENABLED"):
    @app.get("/api/simulator/identities")
    def identities():
        with connect() as db:
            return db.execute(
                """SELECT l.id, l.phone, p.name FROM phone_links l
                   JOIN requester_accounts a ON a.id = l.account_id JOIN people p ON p.id = a.person_id
                   WHERE l.active AND l.approved AND l.test_only ORDER BY l.id"""
            ).fetchall()

    @app.post("/api/simulator/session")
    def select_identity(body: Identity, request: Request, response: Response):
        require_origin(request)
        with connect() as db:
            actor = simulator_actor(db, {"link_id": body.link_id})
            return {**create_session(db, request, response, SIMULATOR_COOKIE, link_id=body.link_id),
                    "link_id": actor["link_id"]}

    @app.get("/api/simulator/conversation")
    def conversation(request: Request):
        with connect() as db:
            session = require_session(db, request, SIMULATOR_COOKIE)
            actor = simulator_actor(db, session)
            return {"csrf": session["csrf"], "link_id": actor["link_id"],
                    "state": bot.view(db, actor["account_id"])}

    @app.post("/api/simulator/actions")
    def chat_action(body: Action, request: Request):
        with connect() as db:
            session = require_session(db, request, SIMULATOR_COOKIE, write=True)
            actor = simulator_actor(db, session)
            return bot.apply(db, actor, body.action, body.revision, body.value, body.message)
