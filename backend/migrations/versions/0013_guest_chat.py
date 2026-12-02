from alembic import op

revision = "0013"
down_revision = "0012"


def upgrade():
    op.execute("ALTER TABLE requester_accounts ADD COLUMN chat_token_hash text UNIQUE")


def downgrade():
    op.execute("ALTER TABLE requester_accounts DROP COLUMN chat_token_hash")
