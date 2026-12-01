import os

import psycopg
from psycopg.rows import dict_row

from . import config


def connect():
    return psycopg.connect(os.environ["DATABASE_URL"], row_factory=dict_row)


def audit(db, actor_type, actor_id, action, target_id, old_status=None, new_status=None, *, event_type_id=None):
    db.execute(
        """INSERT INTO audit_events
           (actor_type, actor_id, action, target_id, old_status, new_status, event_type_id)
           VALUES (%s, %s, %s, %s, %s, %s, %s)""",
        (actor_type, actor_id, action, target_id, old_status, new_status, event_type_id),
    )
