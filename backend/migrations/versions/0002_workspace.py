from alembic import op

revision = "0002"
down_revision = "0001"


def upgrade():
    op.execute("""
        ALTER TABLE event_types ADD COLUMN draft_definition jsonb, ADD COLUMN draft_name text;
        ALTER TABLE event_types ADD COLUMN revision integer NOT NULL DEFAULT 0;
        ALTER TABLE event_types ADD CHECK (
            draft_definition IS NULL OR jsonb_typeof(draft_definition) = 'array'
        );
        ALTER TABLE audit_events ADD COLUMN event_type_id bigint;
        UPDATE audit_events a SET event_type_id = r.event_type_id FROM requests r
            WHERE a.target_id = r.id AND a.action IN ('request_created', 'status_changed');
        UPDATE audit_events a SET event_type_id = f.event_type_id FROM form_versions f
            WHERE a.target_id = f.id AND a.action = 'form_published';
        ALTER TABLE audit_events ADD FOREIGN KEY (event_type_id) REFERENCES event_types;
        CREATE INDEX audit_chronology ON audit_events (occurred_at DESC, id DESC);
        CREATE INDEX audit_event_type ON audit_events (event_type_id, occurred_at DESC);
        CREATE INDEX audit_actor ON audit_events (actor_type, actor_id, occurred_at DESC);
        GRANT INSERT ON people, event_types, form_versions TO prat_runtime;
        GRANT UPDATE (name) ON people TO prat_runtime;
        GRANT UPDATE (name, draft_name, draft_definition, live_version_id, archived, revision),
            DELETE ON event_types TO prat_runtime;
        GRANT USAGE ON SEQUENCE people_id_seq, event_types_id_seq, form_versions_id_seq TO prat_runtime;
    """)


def downgrade():
    op.execute("""
        REVOKE INSERT ON people, event_types, form_versions FROM prat_runtime;
        REVOKE UPDATE (name) ON people FROM prat_runtime;
        REVOKE UPDATE (name, draft_name, draft_definition, live_version_id, archived, revision),
            DELETE ON event_types FROM prat_runtime;
        REVOKE USAGE ON SEQUENCE people_id_seq, event_types_id_seq, form_versions_id_seq FROM prat_runtime;
        DROP INDEX audit_chronology, audit_event_type, audit_actor;
        ALTER TABLE audit_events DROP COLUMN event_type_id;
        ALTER TABLE event_types DROP COLUMN draft_name, DROP COLUMN draft_definition, DROP COLUMN revision;
    """)
