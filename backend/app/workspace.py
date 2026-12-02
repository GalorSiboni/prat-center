from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Path, Query, Request
from psycopg import errors
from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field, StringConstraints, field_validator

from .i18n import http_error, t
from .auth import ADMIN_COOKIE, require_session
from .db import audit, connect
from .exports import date_filter, date_params, dated, excel, status_label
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
    SELECT e.created_at, e.id, e.name, e.active, e.revision, e.live_version_id, e.draft_name, e.draft_definition,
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


PersonName = Annotated[str, StringConstraints(
    strip_whitespace=True, min_length=1, max_length=60, pattern=r"^[^\x00-\x1f\x7f]+$",
)]
PersonUnit = Annotated[str, StringConstraints(
    strip_whitespace=True, min_length=1, max_length=120, pattern=r"^[^\x00-\x1f\x7f]+$",
)]


class PersonDetails(BaseModel):
    first_name: PersonName
    last_name: PersonName
    personal_number: Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^[0-9]{1,20}$")]
    unit: PersonUnit

    def record(self):
        return {"name": f"{self.first_name} {self.last_name}", **self.model_dump()}


PERSON_FIELDS = "id, name, first_name, last_name, personal_number, unit"


def insert_person(db, details):
    return db.execute(f"""
        INSERT INTO people (name, first_name, last_name, personal_number, unit)
        VALUES (%(name)s, %(first_name)s, %(last_name)s, %(personal_number)s, %(unit)s)
        RETURNING {PERSON_FIELDS}
    """, details.record()).fetchone()


def update_person(db, person_id, details):
    return db.execute(f"""
        UPDATE people SET name = %(name)s, first_name = %(first_name)s,
            last_name = %(last_name)s, personal_number = %(personal_number)s, unit = %(unit)s
        WHERE id = %(id)s RETURNING {PERSON_FIELDS}
    """, {"id": person_id, **details.record()}).fetchone()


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
                  event_type_id: QueryId | None = None, q: str = Query("", max_length=120),
                  from_date: date | None = None, to_date: date | None = None, download: bool = False):
    with connect() as db:
        require_session(db, request, ADMIN_COOKIE, access="view")
        if "\x00" in q:
            raise http_error(422, "errors.invalid_search")
        rows = db.execute(REQUESTS + f"""
            WHERE (%(status)s::request_status IS NULL OR r.status = %(status)s)
            AND (%(event)s::bigint IS NULL OR r.event_type_id = %(event)s)
            AND (strpos(lower(r.reference), lower(%(q)s)) > 0 OR
                 strpos(lower(p.name), lower(%(q)s)) > 0 OR strpos(lower(e.name), lower(%(q)s)) > 0)
            AND {date_filter("r.created_at")}
            ORDER BY r.updated_at DESC, r.id DESC
        """, {"status": status, "event": event_type_id, "q": q.strip(), **date_params(from_date, to_date)}).fetchall()
        if download:
            return excel("requests", ["requests.reference", "common.name", "events.type", "common.status", "requests.created_at", "common.updated_at"],
                         ((r["reference"], r["person"], r["event_type"], status_label(r["status"]),
                           dated(r["created_at"]), dated(r["updated_at"]))
                          for r in rows))
        return rows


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
def list_people(request: Request, from_date: date | None = None, to_date: date | None = None,
                download: bool = False):
    with connect() as db:
        session = require_session(db, request, ADMIN_COOKIE, access="view")
        fields = "id, name" if session["role"] == "viewer" else PERSON_FIELDS
        rows = db.execute(f"""
            SELECT {fields}, created_at FROM people WHERE {date_filter("created_at")} ORDER BY name, id
        """, date_params(from_date, to_date)).fetchall()
        if download:
            headers = ["common.name", "exports.created_at"]
            if session["role"] != "viewer":
                headers += ["people.personal_number", "people.unit"]
            return excel("people", headers, (
                [row["name"], dated(row["created_at"])] + (
                    [row["personal_number"], row["unit"]] if session["role"] != "viewer" else []
                ) for row in rows
            ))
        return rows


@router.post("/people", status_code=201)
def add_person(body: PersonDetails, request: Request):
    with connect() as db:
        admin = require_session(db, request, ADMIN_COOKIE, write=True)
        row = insert_person(db, body)
        audit(db, "admin", admin["admin_id"], "person_created", row["id"])
        return row


@router.patch("/people/{person_id}")
def edit_person(person_id: RecordId, body: PersonDetails, request: Request):
    with connect() as db:
        admin = require_session(db, request, ADMIN_COOKIE, write=True)
        row = update_person(db, person_id, body)
        if not row:
            raise http_error(404, "errors.person_not_found")
        audit(db, "admin", admin["admin_id"], "person_updated", person_id)
        return row


@router.get("/event-types")
def list_events(request: Request, from_date: date | None = None, to_date: date | None = None,
                download: bool = False):
    with connect() as db:
        require_session(db, request, ADMIN_COOKIE, access="view")
        rows = db.execute(EVENTS + f"""
            WHERE NOT e.deleted AND {date_filter("e.created_at")} ORDER BY e.active DESC, e.name
        """, date_params(from_date, to_date)).fetchall()
        if download:
            return excel("event-types", ["common.name", "events.live_version", "common.status", "exports.created_at"],
                         ((r["name"], r["live_version"], t("events.active" if r["active"] else "events.inactive"),
                           dated(r["created_at"])) for r in rows))
        return rows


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


def audit_action_label(action):
    keys = {
        "request_created": "requests.create", "status_changed": "requests.update_status",
        "request_deleted": "requests.delete", "event_archived": "audit.event_deactivated",
        "form_published": "audit.form_published", "event_deleted": "audit.event_deleted",
        "event_activated": "audit.event_activated", "event_deactivated": "audit.event_deactivated",
        "person_created": "audit.person_created", "person_updated": "audit.person_updated",
        "branding_updated": "audit.branding_updated", "account_approved": "accounts.approve",
        "account_declined": "accounts.decline", "account_role_changed": "accounts.role_changed",
        "account_approved_without_email": "accounts.approved_without_email",
        "account_verification_requested": "accounts.verification_requested",
        "delivery_settings_changed": "audit.delivery_settings_changed", "phone_link_changed": "audit.phone_link_changed",
    }
    return t(keys[action]) if action in keys else action


@router.get("/audit-logs")
def audit_logs(request: Request, actor: str | None = Query(None, pattern=r"^(system:|(admin|requester|user):[0-9]+)$"),
               event_type_id: QueryId | None = None, from_date: date | None = None,
               to_date: date | None = None, page: int = Query(1, ge=1, le=100000),
               page_size: int | None = None, download: bool = False):
    with connect() as db:
        require_session(db, request, ADMIN_COOKIE)
        if page_size is not None and page_size not in (10, 50, 100):
            raise http_error(422, "errors.invalid_page_size")
        size = page_size if page_size is not None else 25
        rows = db.execute(f"""
            SELECT a.id, a.actor_type, {ACTOR_LABEL} AS actor, a.action, a.occurred_at,
                   a.old_status, a.new_status, a.target_id, e.name AS event_type, r.reference
            {AUDIT_FROM}
            LEFT JOIN event_types e ON e.id = a.event_type_id
            LEFT JOIN requests r ON a.action IN ('request_created', 'status_changed', 'request_deleted') AND r.id = a.target_id
            WHERE (%(actor)s::text IS NULL OR {ACTOR_KEY} = %(actor)s)
            AND (%(event)s::bigint IS NULL OR a.event_type_id = %(event)s)
            AND {date_filter("a.occurred_at")}
            ORDER BY a.occurred_at DESC, a.id DESC LIMIT %(limit)s OFFSET %(offset)s
        """, {"actor": actor, "event": event_type_id, **date_params(from_date, to_date),
              "system_name": t("actors.system"), "limit": None if download else size + 1,
              "offset": 0 if download else (page - 1) * size}).fetchall()
        if download:
            return excel("audit-log", ["audit.timestamp", "audit.user", "audit.action", "events.type",
                                       "audit.record", "exports.old_status", "exports.new_status"],
                         ((dated(r["occurred_at"]), r["actor"], audit_action_label(r["action"]), r["event_type"],
                           r["reference"] or r["target_id"], status_label(r["old_status"]), status_label(r["new_status"]))
                          for r in rows))
        return {"rows": rows[:size], "has_more": len(rows) > size}
