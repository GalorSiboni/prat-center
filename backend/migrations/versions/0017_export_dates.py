from alembic import op

revision = "0017"
down_revision = "0016"


def upgrade():
    op.execute("""
        ALTER TABLE people ADD COLUMN created_at timestamptz;
        ALTER TABLE event_types ADD COLUMN created_at timestamptz;
        ALTER TABLE admins ADD COLUMN created_at timestamptz;
        UPDATE people p SET created_at = dates.created_at
        FROM (
            SELECT target_id, min(occurred_at) AS created_at FROM audit_events
            WHERE action = 'person_created' GROUP BY target_id
        ) dates WHERE dates.target_id = p.id;
        UPDATE event_types e SET created_at = dates.created_at
        FROM (
            SELECT event_type_id, min(occurred_at) AS created_at FROM audit_events
            WHERE action = 'form_published' GROUP BY event_type_id
        ) dates WHERE dates.event_type_id = e.id;
        ALTER TABLE people ALTER COLUMN created_at SET DEFAULT now();
        ALTER TABLE event_types ALTER COLUMN created_at SET DEFAULT now();
        ALTER TABLE admins ALTER COLUMN created_at SET DEFAULT now();
    """)


def downgrade():
    op.execute("""
        ALTER TABLE people DROP COLUMN created_at;
        ALTER TABLE event_types DROP COLUMN created_at;
        ALTER TABLE admins DROP COLUMN created_at;
    """)
