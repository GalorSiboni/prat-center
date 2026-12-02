from alembic import op

revision = "0014"
down_revision = "0013"


def upgrade():
    op.execute("""
        ALTER TABLE requester_accounts ADD COLUMN chat_phone text, ADD COLUMN personal_number text;
        GRANT UPDATE (chat_phone, personal_number) ON requester_accounts TO prat_runtime;
    """)


def downgrade():
    op.execute("ALTER TABLE requester_accounts DROP COLUMN chat_phone, DROP COLUMN personal_number")
