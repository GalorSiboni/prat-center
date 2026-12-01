from psycopg.types.json import Jsonb

from .db import audit
from .forms import validate_answers


def create_request(db, *, person_id, event_type_id, version_id, definition, values,
                   actor_type, actor_id, attempt_id=None, intake_message=None):
    answers = validate_answers(definition, values) if intake_message is None else {}
    status = "pending_review" if intake_message is not None else "open"
    row = db.execute(
        """INSERT INTO requests (person_id, requester_id, event_type_id, form_version_id, attempt_id, answers, intake_message, status)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s) RETURNING id, reference""",
        (person_id, actor_id if actor_type == "requester" else None, event_type_id,
         version_id, attempt_id, Jsonb(answers), intake_message, status),
    ).fetchone()
    audit(db, actor_type, actor_id, "request_created", row["id"], new_status=status,
          event_type_id=event_type_id)
    return row
