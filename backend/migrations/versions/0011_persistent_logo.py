from alembic import op

revision = "0011"
down_revision = "0010"


def upgrade():
    op.execute("""
        ALTER TABLE workspace_branding ADD COLUMN logo_data bytea;
        ALTER TABLE workspace_branding ADD CHECK (
            logo_data IS NULL OR (logo_key IS NOT NULL AND octet_length(logo_data) BETWEEN 1 AND 1048576)
        );
    """)


def downgrade():
    op.execute("ALTER TABLE workspace_branding DROP COLUMN logo_data")
