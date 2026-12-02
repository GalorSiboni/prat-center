from alembic import op

revision = "0016"
down_revision = "0015"


def upgrade():
    op.execute("""
        ALTER TABLE workspace_branding ADD COLUMN background_logo_data bytea,
            ADD COLUMN background_logo_type text;
    """)


def downgrade():
    op.execute("""
        ALTER TABLE workspace_branding DROP COLUMN background_logo_data,
            DROP COLUMN background_logo_type;
    """)
