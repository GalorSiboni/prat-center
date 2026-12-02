from uuid import UUID, uuid4

from psycopg.types.json import Jsonb

from .i18n import t
from .forms import validate_answer
from .request_service import create_request


class BotError(Exception):
    def __init__(self, message, status=422, *, code=None):
        self.message = message
        self.status = status
        self.code = code


def form(db, state):
    return db.execute(
        "SELECT definition FROM form_versions WHERE id = %s", (state["form_version_id"],)
    ).fetchone()["definition"]


def next_field(definition, answers):
    return next((field for field in definition if field["id"] not in answers), None)


def labeled_answers(definition, answers):
    return [
        {
            "label": field["label"],
            "kind": field["kind"],
            "value": next(
                (choice["label"] for choice in field["choices"] if choice["id"] == answers[field["id"]]),
                answers[field["id"]],
            ),
        }
        for field in definition if field["id"] in answers
    ]


def requests_for(db, account_id, reference=None):
    query = """
        SELECT r.reference, e.name AS event_type, r.status, r.updated_at, e.active AND NOT e.deleted AS event_active
        FROM requests r JOIN event_types e ON e.id = r.event_type_id
        WHERE NOT r.deleted AND (r.requester_id = %(actor)s OR (r.requester_id IS NULL AND
            r.person_id = (SELECT person_id FROM requester_accounts WHERE id = %(actor)s)))
    """
    params = {"actor": account_id}
    if reference is not None:
        query += " AND r.reference = %(reference)s"
        params["reference"] = reference
    return db.execute(query + " ORDER BY r.updated_at DESC, r.id DESC", params).fetchall()


def view(db, account_id, state=None):
    state = state or db.execute(
        "SELECT * FROM conversations WHERE account_id = %s", (account_id,)
    ).fetchone() or {"step": "menu", "revision": 0}
    result = {"step": state["step"], "revision": state["revision"]}
    match state["step"]:
        case "events":
            result["events"] = db.execute("""
                SELECT id, name FROM event_types WHERE active AND NOT deleted
                AND live_version_id IS NOT NULL ORDER BY name
            """).fetchall()
        case "answer" | "summary":
            if state["step"] == "answer" and state["free_text"]:
                return {**result, "step": "free_text", "attempt_id": state["attempt_id"]}
            definition = form(db, state)
            result["answers"] = labeled_answers(definition, state["answers"])
            if state["step"] == "answer":
                result["field"] = next_field(definition, state["answers"])
            else:
                result["attempt_id"] = state["attempt_id"]
        case "done":
            try:
                result["reference"] = existing_reference(db, account_id, state["attempt_id"])
            except BotError:
                result.update(step="unavailable")
        case "lookup":
            result["requests"] = requests_for(db, account_id)
    return result


def existing_reference(db, account_id, attempt_id):
    row = db.execute(
        "SELECT reference, deleted FROM requests WHERE requester_id = %s AND attempt_id = %s",
        (account_id, attempt_id),
    ).fetchone()
    if row and row["deleted"]:
        raise BotError(t("errors.request_unavailable"), 404)
    return row["reference"] if row else None


def finish_request(db, actor, state, *, message=None):
    event = db.execute("SELECT active, deleted FROM event_types WHERE id = %s FOR SHARE",
                       (state["event_type_id"],)).fetchone()
    if not event or not event["active"] or event["deleted"]:
        raise BotError(t("errors.event_intake_unavailable"), 409)
    create_request(
        db, person_id=actor["person_id"], actor_type=actor.get("actor_type", "requester"),
        actor_id=actor.get("actor_id", actor["account_id"]), requester_id=actor["account_id"],
        event_type_id=state["event_type_id"], version_id=state["form_version_id"],
        definition=form(db, state) if message is None else [], values=state["answers"],
        attempt_id=state["attempt_id"], intake_message=message,
    )
    state["step"] = "done"


def apply(db, actor, action, revision, value, message=None):
    account_id = actor["account_id"]
    attempt_id = None
    if action in {"confirm", "submit"}:
        try:
            attempt_id = UUID(str(value))
        except ValueError as error:
            raise BotError(t("errors.cannot_confirm")) from error
        reference = existing_reference(db, account_id, attempt_id)
        if reference:
            return {**view(db, account_id), "confirmed_reference": reference}

    db.execute(
        "INSERT INTO conversations (account_id) VALUES (%s) ON CONFLICT DO NOTHING", (account_id,)
    )
    state = db.execute(
        "SELECT * FROM conversations WHERE account_id = %s FOR UPDATE", (account_id,)
    ).fetchone()
    if attempt_id:
        reference = existing_reference(db, account_id, attempt_id)
        if reference:
            return {**view(db, account_id, state), "confirmed_reference": reference}
    if state["revision"] != revision:
        raise BotError(t("errors.conversation_changed"), 409, code="errors.conversation_changed")

    step = state["step"]
    if action == "menu":
        state.update(step="menu", event_type_id=None, form_version_id=None, answers={}, attempt_id=None, free_text=False)
    elif step == "menu" and action == "lookup":
        state["step"] = "lookup"
    elif step == "menu" and action == "start":
        state["step"] = "events"
    elif step == "events" and action == "select" and type(value) is int and 0 < value < 2**63:
        event = db.execute("""
            SELECT live_version_id FROM event_types
            WHERE id = %s AND active AND NOT deleted AND live_version_id IS NOT NULL
        """, (value,)).fetchone()
        if not event:
            raise BotError(t("errors.event_unavailable"))
        state.update(step="answer", event_type_id=value, form_version_id=event["live_version_id"],
                     free_text=True, attempt_id=uuid4())
    elif step == "answer" and action == "submit" and state["attempt_id"] == attempt_id and state["free_text"]:
        try:
            message = validate_answer({"kind": "long_text", "required": True}, message)
        except ValueError as error:
            raise BotError(str(error)) from error
        finish_request(db, actor, state, message=message)
    elif step == "answer" and action == "answer" and not state["free_text"]:
        definition = form(db, state)
        field = next_field(definition, state["answers"])
        try:
            state["answers"][field["id"]] = validate_answer(field, value)
        except ValueError as error:
            raise BotError(str(error)) from error
        if next_field(definition, state["answers"]) is None:
            state["step"] = "summary"
    elif step == "summary" and action == "confirm" and state["attempt_id"] == attempt_id:
        finish_request(db, actor, state)
    elif step == "lookup" and action == "reference" and isinstance(value, str):
        matches = [] if "\x00" in value else requests_for(db, account_id, value.strip())
        if not matches:
            raise BotError(t("errors.request_unavailable"), 404)
        return {"step": step, "revision": state["revision"], "requests": matches}
    else:
        raise BotError(t("errors.invalid_chat_action"))

    db.execute(
        """UPDATE conversations SET step = %s, event_type_id = %s, form_version_id = %s,
           answers = %s, attempt_id = %s, free_text = %s, revision = revision + 1 WHERE account_id = %s""",
        (state["step"], state["event_type_id"], state["form_version_id"], Jsonb(state["answers"]),
         state["attempt_id"], state["free_text"], account_id),
    )
    state["revision"] += 1
    return view(db, account_id, state)
