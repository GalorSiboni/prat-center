from alembic import op

revision = "0005"
down_revision = "0004"


def upgrade():
    op.execute("""
        ALTER TABLE conversations ADD COLUMN free_text boolean NOT NULL DEFAULT false;
        ALTER TABLE requests ADD COLUMN intake_message text;
        ALTER TABLE requests ADD CHECK (char_length(intake_message) BETWEEN 1 AND 2000);
        GRANT UPDATE (free_text) ON conversations TO prat_runtime;
    """)


def downgrade():
    op.execute("""
        UPDATE requests SET answers = answers || jsonb_build_object('intake_message', intake_message)
            WHERE intake_message IS NOT NULL;
        ALTER TABLE requests DROP COLUMN intake_message;
        ALTER TABLE conversations DROP COLUMN free_text;
    """)
