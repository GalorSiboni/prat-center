from alembic import op

revision = "0006"
down_revision = "0005"


def upgrade():
    op.execute("""
        ALTER TABLE event_types ADD COLUMN deleted_at timestamptz;
        ALTER TABLE event_types ADD CHECK (deleted_at IS NULL OR archived);
        ALTER TABLE event_types DROP CONSTRAINT event_types_name_key;
        CREATE UNIQUE INDEX event_types_available_name ON event_types (name) WHERE deleted_at IS NULL;
        CREATE INDEX active_requests_by_event ON requests (event_type_id)
            WHERE status IN ('open', 'in_progress', 'waiting_for_info');
        GRANT UPDATE (deleted_at) ON event_types TO prat_runtime;
    """)


def downgrade():
    op.execute("""
        DROP INDEX active_requests_by_event, event_types_available_name;
        ALTER TABLE event_types ADD UNIQUE (name);
        ALTER TABLE event_types DROP COLUMN deleted_at;
    """)
