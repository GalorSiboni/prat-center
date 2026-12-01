from alembic import op

revision = "0008"
down_revision = "0007"


def upgrade():
    op.execute("""
        ALTER TABLE event_types RENAME COLUMN archived TO active;
        UPDATE event_types SET active = NOT active;
        ALTER TABLE event_types ALTER COLUMN active SET DEFAULT true;
        ALTER TABLE requests ADD COLUMN deleted boolean NOT NULL DEFAULT false;
        GRANT UPDATE (deleted) ON requests TO prat_runtime;
        DROP INDEX active_request_per_type, active_requests_by_event;
        CREATE UNIQUE INDEX active_request_per_type ON requests (person_id, event_type_id)
            WHERE NOT deleted AND status IN ('open', 'in_progress', 'waiting_for_info');
        CREATE INDEX active_requests_by_event ON requests (event_type_id)
            WHERE NOT deleted AND status IN ('open', 'in_progress', 'waiting_for_info');
    """)


def downgrade():
    op.execute("""
        DROP INDEX active_request_per_type, active_requests_by_event;
        ALTER TABLE requests DROP COLUMN deleted;
        CREATE UNIQUE INDEX active_request_per_type ON requests (person_id, event_type_id)
            WHERE status IN ('open', 'in_progress', 'waiting_for_info');
        CREATE INDEX active_requests_by_event ON requests (event_type_id)
            WHERE status IN ('open', 'in_progress', 'waiting_for_info');
        UPDATE event_types SET active = NOT active;
        ALTER TABLE event_types ALTER COLUMN active SET DEFAULT false;
        ALTER TABLE event_types RENAME COLUMN active TO archived;
    """)
