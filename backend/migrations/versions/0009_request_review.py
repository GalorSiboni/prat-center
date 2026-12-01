from alembic import op

revision = "0009"
down_revision = "0008"


def upgrade():
    # PostgreSQL requires a new enum value to be committed before indexes can use it.
    with op.get_context().autocommit_block():
        op.execute("ALTER TYPE request_status ADD VALUE IF NOT EXISTS 'pending_review'")
    op.execute("""
        DROP INDEX active_request_per_type, active_requests_by_event;
        CREATE UNIQUE INDEX active_request_per_type ON requests (person_id, event_type_id)
            WHERE NOT deleted AND status IN ('pending_review', 'open', 'in_progress', 'waiting_for_info');
        CREATE INDEX active_requests_by_event ON requests (event_type_id)
            WHERE NOT deleted AND status IN ('pending_review', 'open', 'in_progress', 'waiting_for_info');
        GRANT UPDATE (answers) ON requests TO prat_runtime;
    """)


def downgrade():
    op.execute("""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM requests WHERE status = 'pending_review')
               OR EXISTS (SELECT 1 FROM audit_events
                          WHERE old_status = 'pending_review' OR new_status = 'pending_review') THEN
                RAISE EXCEPTION 'Cannot downgrade after recording pending review requests';
            END IF;
        END $$;
        DROP INDEX active_request_per_type, active_requests_by_event;
        CREATE UNIQUE INDEX active_request_per_type ON requests (person_id, event_type_id)
            WHERE NOT deleted AND status IN ('open', 'in_progress', 'waiting_for_info');
        CREATE INDEX active_requests_by_event ON requests (event_type_id)
            WHERE NOT deleted AND status IN ('open', 'in_progress', 'waiting_for_info');
        REVOKE UPDATE (answers) ON requests FROM prat_runtime;
    """)
