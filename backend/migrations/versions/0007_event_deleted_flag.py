from alembic import op

revision = "0007"
down_revision = "0006"


def upgrade():
    op.execute("""
        ALTER TABLE event_types ADD COLUMN deleted boolean NOT NULL DEFAULT false;
        UPDATE event_types SET deleted = true WHERE deleted_at IS NOT NULL;
        ALTER TABLE event_types DROP COLUMN deleted_at;
        CREATE UNIQUE INDEX event_types_available_name ON event_types (name) WHERE NOT deleted;
        GRANT UPDATE (deleted) ON event_types TO prat_runtime;
        REVOKE DELETE ON event_types FROM prat_runtime;
    """)


def downgrade():
    op.execute("""
        ALTER TABLE event_types ADD COLUMN deleted_at timestamptz;
        UPDATE event_types SET archived = true, deleted_at = now() WHERE deleted;
        ALTER TABLE event_types ADD CHECK (deleted_at IS NULL OR archived);
        ALTER TABLE event_types DROP COLUMN deleted;
        CREATE UNIQUE INDEX event_types_available_name ON event_types (name) WHERE deleted_at IS NULL;
        GRANT UPDATE (deleted_at), DELETE ON event_types TO prat_runtime;
    """)
