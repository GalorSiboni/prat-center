import os

import psycopg
from argon2 import PasswordHasher
from psycopg.types.json import Jsonb

from .i18n import t
from .config import migration_url
from .db import audit
from .forms import validate_definition

DEFINITION = [
    {"id": "recipient", "kind": "text", "label": t("demo.recipient_label")},
    {"id": "language", "kind": "select", "label": t("demo.language_label"), "choices": [
        {"id": "he", "label": t("demo.hebrew")}, {"id": "en", "label": t("demo.english")},
    ]},
]


def main():
    with psycopg.connect(migration_url()) as db:
        db.execute("SELECT pg_advisory_xact_lock(461208)")
        username = os.getenv("ADMIN_USERNAME", "admin")
        if not db.execute("SELECT 1 FROM admins WHERE username = %s", (username,)).fetchone():
            password = os.environ["ADMIN_PASSWORD"]
            if len(password) < 12:
                raise ValueError("Set ADMIN_PASSWORD to at least 12 characters")
            db.execute(
                "INSERT INTO admins (username, password_hash) VALUES (%s, %s)",
                (username, PasswordHasher().hash(password)),
            )
        phone = "+12025550101"
        if not db.execute("SELECT 1 FROM phone_links WHERE phone = %s", (phone,)).fetchone():
            person = db.execute("INSERT INTO people (name) VALUES (%s) RETURNING id", (t("demo.person_name"),)).fetchone()[0]
            account = db.execute(
                "INSERT INTO requester_accounts (person_id) VALUES (%s) RETURNING id", (person,)
            ).fetchone()[0]
            db.execute(
                """INSERT INTO phone_links (account_id, phone, active, approved, test_only)
                   VALUES (%s, %s, true, true, true)""", (account, phone),
            )
        event = db.execute(
            """INSERT INTO event_types (name) SELECT %(name)s
               WHERE NOT EXISTS (SELECT 1 FROM event_types WHERE name = %(name)s)
               ON CONFLICT DO NOTHING RETURNING id""", {"name": t("demo.event_name")},
        ).fetchone()
        if event:
            version = db.execute(
                """INSERT INTO form_versions (event_type_id, version, definition)
                   VALUES (%s, 1, %s) RETURNING id""",
                (event[0], Jsonb(validate_definition(DEFINITION))),
            ).fetchone()[0]
            db.execute("UPDATE event_types SET live_version_id = %s WHERE id = %s", (version, event[0]))
            audit(db, "system", None, "form_published", version, event_type_id=event[0])


if __name__ == "__main__":
    main()
