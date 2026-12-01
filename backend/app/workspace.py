from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Path, Query, Request
from psycopg import errors
from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field, field_validator

from .i18n import http_error, t
from .auth import ADMIN_COOKIE, require_session
from .db import audit, connect
from .forms import validate_definition
from .request_service import create_request

router = APIRouter(prefix="/api/admin")
Status = Literal["pending_review", "open", "in_progress", "waiting_for_info", "resolved", "cancelled"]
RecordId = Annotated[int, Path(gt=0, lt=2**63)]
QueryId = Annotated[int, Query(gt=0, lt=2**63)]
Active = ("pending_review", "open", "in_progress", "waiting_for_info")
REQUESTS = """
    SELECT r.id, r.reference, p.name AS person, e.name AS event_type, r.status,
           r.updated_at, r.created_at, e.active AND NOT e.deleted AS event_active
    FROM requests r JOIN people p ON p.id = r.person_id
    JOIN event_types e ON e.id = r.event_type_id AND NOT r.deleted
"""
EVENTS = """
    SELECT e.id, e.name, e.active, e.revision, e.live_version_id, e.draft_name, e.draft_definition,
           f.version AS live_version, f.definition AS live_definition
    FROM event_types e LEFT JOIN form_versions f ON f.id = e.live_version_id
"""


class Named(BaseModel):
    name: str = Field(min_length=1, max_length=120)

    @field_validator("name")
    @classmethod
    def clean_name(cls, value):
        if not value.strip() or "\x00" in value:
            raise ValueError(t("errors.invalid_name"))
        return value.strip()


class PhoneLink(BaseModel):
    phone: str = Field(pattern=r"^$|^\+[1-9][0-9]{7,14}$")


class Draft(Named):
    definition: list[dict] = Field(max_length=40)
    revision: int | None = Field(default=None, ge=0)


class Revision(BaseModel):
    revision: int = Field(ge=0)


class Activation(Revision):
    active: bool


class EventDeletion(BaseModel):
    delete_requests: bool = False


class Submission(BaseModel):
    person_id: int = Field(gt=0, lt=2**63)
    event_type_id: int = Field(gt=0, lt=2**63)
    form_version_id: int = Field(gt=0, lt=2**63)
    answers: dict[str, str | bool | None] = Field(max_length=40)


@router.get("/requests")
def list_requests(request: Request, status: Status | None = None,
                  event_type_id: QueryId | None = None, q: str = Query("", max_length=120)):
    with connect() as db:
        require_session(db, request, ADMIN_COOKIE, access="view")
        if "\x00" in q:
            raise http_error(422, "errors.invalid_search")
        return db.execute(REQUESTS + """
            WHERE (%(status)s::request_status IS NULL OR r.status = %(status)s)
            AND (%(event)s::bigint IS NULL OR r.event_type_id = %(event)s)
            AND (strpos(lower(r.reference), lower(%(q)s)) > 0 OR
                 strpos(lower(p.name), lower(%(q)s)) > 0 OR strpos(lower(e.name), lower(%(q)s)) > 0)
            ORDER BY r.updated_at DESC, r.id DESC
        """, {"status": status, "event": event_type_id, "q": q.strip()}).fetchall()


@router.post("/requests", status_code=201)
def submit_request(body: Submission, request: Request):
    with connect() as db:
        admin = require_session(db, request, ADMIN_COOKIE, write=True, access="create")
        person = db.execute("SELECT id FROM people WHERE id = %s", (body.person_id,)).fetchone()
        if not person:
            raise http_error(404, "errors.person_unavailable")
        form = db.execute("""
            SELECT f.definition FROM event_types e JOIN form_versions f
            ON f.id = e.live_version_id WHERE e.id = %s AND f.id = %s AND e.active AND NOT e.deleted
            FOR SHARE OF e
        """, (body.event_type_id, body.form_version_id)).fetchone()
        if not form:
            raise http_error(409, "errors.form_version_changed")
        try:
            return create_request(
                db, person_id=body.person_id, event_type_id=body.event_type_id,
                version_id=body.form_version_id, definition=form["definition"], values=body.answers,
                actor_type="admin" if admin["role"] == "admin" else "user", actor_id=admin["admin_id"],
            )
        except ValueError as error:
            raise HTTPException(422, str(error)) from error


@router.get("/dashboard")
def dashboard(request: Request):
    with connect() as db:
        db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        require_session(db, request, ADMIN_COOKIE, access="view")
        statuses = db.execute("SELECT status, count(*) AS count FROM requests WHERE NOT deleted GROUP BY status").fetchall()
        events = db.execute("""
            SELECT e.id, e.name, count(r.id) AS count FROM event_types e
            JOIN requests r ON r.event_type_id = e.id WHERE NOT e.deleted AND NOT r.deleted GROUP BY e.id ORDER BY count DESC, e.name
        """).fetchall()
        waiting = db.execute(REQUESTS + """
            WHERE r.status = 'waiting_for_info' ORDER BY r.updated_at, r.id LIMIT 5
        """).fetchall()
        oldest = db.execute(REQUESTS + """
            WHERE r.status = ANY(%s::request_status[]) ORDER BY r.created_at, r.id LIMIT 5
        """, (list(Active),)).fetchall()
        return {"statuses": statuses, "events": events, "waiting": waiting, "oldest": oldest}


@router.get("/people")
def list_people(request: Request):
    with connect() as db:
        session = require_session(db, request, ADMIN_COOKIE, access="view")
        if session["role"] != "admin":
            return db.execute("SELECT id, name FROM people ORDER BY name, id").fetchall()
        return db.execute("""
            SELECT p.id, p.name, (
                SELECT l.phone FROM phone_links l JOIN requester_accounts a ON a.id = l.account_id
                WHERE a.person_id = p.id AND l.active AND l.approved AND NOT l.test_only
                ORDER BY l.id DESC LIMIT 1
            ) AS phone FROM people p ORDER BY p.name, p.id
        """).fetchall()


@router.put("/people/{person_id}/whatsapp")
def link_whatsapp(person_id: RecordId, body: PhoneLink, request: Request):
    with connect() as db:
        admin = require_session(db, request, ADMIN_COOKIE, write=True)
        db.execute("SELECT pg_advisory_xact_lock(461212)")
        if not db.execute("SELECT 1 FROM people WHERE id = %s", (person_id,)).fetchone():
            raise http_error(404, "errors.person_not_found")
        db.execute("""
            UPDATE phone_links l SET active = false FROM requester_accounts a
            WHERE a.id = l.account_id AND a.person_id = %s AND l.active AND NOT l.test_only
        """, (person_id,))
        if body.phone:
            account = db.execute("""
                SELECT id FROM requester_accounts WHERE person_id = %s ORDER BY id LIMIT 1
            """, (person_id,)).fetchone()
            if not account:
                account = db.execute("""
                    INSERT INTO requester_accounts (person_id) VALUES (%s) RETURNING id
                """, (person_id,)).fetchone()
            try:
                db.execute("""
                    INSERT INTO phone_links (account_id, phone, active, approved, test_only)
                    VALUES (%s, %s, true, true, false)
                """, (account["id"], body.phone))
            except errors.UniqueViolation:
                raise http_error(409, "whatsapp.phone_used") from None
        audit(db, "admin", admin["admin_id"], "phone_link_changed", person_id)
    return {"ok": True}


@router.post("/people", status_code=201)
def add_person(body: Named, request: Request):
    with connect() as db:
        admin = require_session(db, request, ADMIN_COOKIE, write=True)
        row = db.execute("INSERT INTO people (name) VALUES (%s) RETURNING id, name", (body.name,)).fetchone()
        audit(db, "admin", admin["admin_id"], "person_created", row["id"])
        return row


@router.patch("/people/{person_id}")
def edit_person(person_id: RecordId, body: Named, request: Request):
    with connect() as db:
        admin = require_session(db, request, ADMIN_COOKIE, write=True)
        row = db.execute("UPDATE people SET name = %s WHERE id = %s RETURNING id, name",
                         (body.name, person_id)).fetchone()
        if not row:
            raise http_error(404, "errors.person_not_found")
        audit(db, "admin", admin["admin_id"], "person_updated", person_id)
        return row


@router.get("/event-types")
def list_events(request: Request):
    with connect() as db:
        require_session(db, request, ADMIN_COOKIE, access="view")
        return db.execute(EVENTS + " WHERE NOT e.deleted ORDER BY e.active DESC, e.name").fetchall()


def checked_definition(definition, *, publish):
    try:
        return Jsonb(validate_definition(definition, publish=publish))
    except ValueError as error:
        raise http_error(422, "errors.invalid_form_definition") from error


def lock_event(db, event_id, revision):
    event = db.execute("SELECT * FROM event_types WHERE id = %s FOR UPDATE", (event_id,)).fetchone()
    if not event or event["deleted"]:
        raise http_error(404, "errors.event_not_found")
    if event["revision"] != revision:
        raise http_error(409, "errors.event_changed")
    return event


def save_event(db, body, event_id=None, *, publish=False):
    definition = checked_definition(body.definition, publish=publish)
    try:
        if event_id is None:
            return db.execute("""
                INSERT INTO event_types (name, draft_definition) VALUES (%s, %s) RETURNING *
            """, (body.name, definition)).fetchone()
        lock_event(db, event_id, body.revision)
        return db.execute("""
            UPDATE event_types SET name = CASE WHEN %s OR live_version_id IS NULL THEN %s ELSE name END,
                draft_name = %s, draft_definition = %s, revision = revision + 1
            WHERE id = %s RETURNING *
        """, (publish, body.name, body.name, definition, event_id)).fetchone()
    except errors.UniqueViolation as error:
        raise http_error(409, "errors.duplicate_event_name") from error


@router.post("/event-types", status_code=201)
def add_event(body: Draft, request: Request):
    with connect() as db:
        require_session(db, request, ADMIN_COOKIE, write=True)
        return save_event(db, body)


@router.put("/event-types/{event_id}/draft")
def edit_draft(event_id: RecordId, body: Draft, request: Request):
    with connect() as db:
        require_session(db, request, ADMIN_COOKIE, write=True)
        return save_event(db, body, event_id)


def publish(db, admin_id, body, event_id=None):
    event = save_event(db, body, event_id, publish=True)
    version = db.execute("""
        INSERT INTO form_versions (event_type_id, version, definition)
        SELECT %s, coalesce(max(version), 0) + 1, %s FROM form_versions WHERE event_type_id = %s
        RETURNING id, version
    """, (event["id"], Jsonb(event["draft_definition"]), event["id"])).fetchone()
    db.execute("""
        UPDATE event_types SET live_version_id = %s, draft_definition = NULL, draft_name = NULL
        WHERE id = %s
    """, (version["id"], event["id"]))
    audit(db, "admin", admin_id, "form_published", version["id"], event_type_id=event["id"])
    return version


@router.post("/event-types/publish", status_code=201)
def publish_new_event(body: Draft, request: Request):
    with connect() as db:
        admin = require_session(db, request, ADMIN_COOKIE, write=True)
        return publish(db, admin["admin_id"], body)


@router.post("/event-types/{event_id}/publish")
def publish_event(event_id: RecordId, body: Draft, request: Request):
    with connect() as db:
        admin = require_session(db, request, ADMIN_COOKIE, write=True)
        return publish(db, admin["admin_id"], body, event_id)


@router.patch("/event-types/{event_id}/activation")
def set_event_activation(event_id: RecordId, body: Activation, request: Request):
    with connect() as db:
        admin = require_session(db, request, ADMIN_COOKIE, write=True)
        event = lock_event(db, event_id, body.revision)
        if event["active"] != body.active:
            db.execute("UPDATE event_types SET active = %s, revision = revision + 1 WHERE id = %s",
                       (body.active, event_id))
            action = "event_activated" if body.active else "event_deactivated"
            audit(db, "admin", admin["admin_id"], action, event_id, event_type_id=event_id)
        return {"ok": True}


def mark_event_deleted(db, event_id, admin_id):
    deleted = db.execute("""
        UPDATE event_types SET deleted = true WHERE id = %s AND NOT deleted RETURNING id
    """, (event_id,)).fetchone()
    if not deleted:
        raise http_error(404, "errors.event_not_found")
    audit(db, "admin", admin_id, "event_deleted", event_id, event_type_id=event_id)


@router.delete("/event-types/{event_id}")
def delete_event(event_id: RecordId, request: Request, body: EventDeletion | None = None):
    with connect() as db:
        admin = require_session(db, request, ADMIN_COOKIE, write=True)
        mark_event_deleted(db, event_id, admin["admin_id"])
        deleted_requests = 0
        if body and body.delete_requests:
            deleted_requests = db.execute("""
                WITH removed AS (
                    UPDATE requests SET deleted = true
                    WHERE event_type_id = %(event)s AND NOT deleted
                    RETURNING id
                )
                INSERT INTO audit_events (actor_type, actor_id, action, target_id, event_type_id)
                SELECT 'admin', %(admin)s, 'request_deleted', id, %(event)s FROM removed
            """, {"event": event_id, "admin": admin["admin_id"]}).rowcount
        return {"ok": True, "deleted_requests": deleted_requests}


@router.delete("/event-types/{event_id}/draft")
def discard_draft(event_id: RecordId, body: Revision, request: Request):
    with connect() as db:
        admin = require_session(db, request, ADMIN_COOKIE, write=True)
        event = lock_event(db, event_id, body.revision)
        if event["live_version_id"] is None:
            mark_event_deleted(db, event_id, admin["admin_id"])
        else:
            db.execute("""
                UPDATE event_types SET draft_definition = NULL, draft_name = NULL, revision = revision + 1 WHERE id = %s
            """, (event_id,))
        return {"ok": True}


AUDIT_FROM = """
    FROM audit_events a
    LEFT JOIN admins x ON a.actor_type IN ('admin', 'user') AND a.actor_id = x.id
    LEFT JOIN requester_accounts ra ON a.actor_type = 'requester' AND a.actor_id = ra.id
    LEFT JOIN people p ON p.id = ra.person_id
"""
ACTOR_LABEL = "COALESCE(x.username, p.name, %(system_name)s)"
ACTOR_KEY = "a.actor_type || ':' || COALESCE(a.actor_id::text, '')"


@router.get("/audit-actors")
def audit_actors(request: Request):
    with connect() as db:
        require_session(db, request, ADMIN_COOKIE)
        return db.execute(f"""
            SELECT DISTINCT {ACTOR_KEY} AS key, {ACTOR_LABEL} AS name, a.actor_type
            {AUDIT_FROM} ORDER BY name, key
        """, {"system_name": t("actors.system")}).fetchall()


@router.get("/audit-logs")
def audit_logs(request: Request, actor: str | None = Query(None, pattern=r"^(system:|(admin|requester|user):[0-9]+)$"),
               event_type_id: QueryId | None = None, from_date: date | None = None,
               to_date: date | None = None, page: int = Query(1, ge=1, le=100000),
               page_size: int | None = None):
    with connect() as db:
        require_session(db, request, ADMIN_COOKIE)
        if page_size is not None and page_size not in (10, 50, 100):
            raise http_error(422, "errors.invalid_page_size")
        size = page_size if page_size is not None else 25
        if from_date and to_date and from_date > to_date:
            raise http_error(422, "errors.invalid_date_range")
        rows = db.execute(f"""
            SELECT a.id, a.actor_type, {ACTOR_LABEL} AS actor, a.action, a.occurred_at,
                   a.old_status, a.new_status, a.target_id, e.name AS event_type, r.reference
            {AUDIT_FROM}
            LEFT JOIN event_types e ON e.id = a.event_type_id
            LEFT JOIN requests r ON a.action IN ('request_created', 'status_changed', 'request_deleted') AND r.id = a.target_id
            WHERE (%(actor)s::text IS NULL OR {ACTOR_KEY} = %(actor)s)
            AND (%(event)s::bigint IS NULL OR a.event_type_id = %(event)s)
            AND (%(start)s::date IS NULL OR a.occurred_at >= (%(start)s::date::timestamp AT TIME ZONE 'Asia/Jerusalem'))
            AND (%(end)s::date IS NULL OR a.occurred_at < ((%(end)s::date::timestamp + interval '1 day') AT TIME ZONE 'Asia/Jerusalem'))
            ORDER BY a.occurred_at DESC, a.id DESC LIMIT %(limit)s OFFSET %(offset)s
        """, {"actor": actor, "event": event_type_id, "start": from_date, "end": to_date,
              "system_name": t("actors.system"), "limit": size + 1, "offset": (page - 1) * size}).fetchall()
        return {"rows": rows[:size], "has_more": len(rows) > size}
