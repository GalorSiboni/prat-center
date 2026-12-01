from alembic import op

revision = "0003"
down_revision = "0002"


def upgrade():
    op.execute("""
        CREATE TABLE workspace_branding (
            id boolean PRIMARY KEY DEFAULT true CHECK (id),
            name text NOT NULL DEFAULT '' CHECK (char_length(name) <= 60),
            logo bytea,
            logo_type text,
            CHECK ((logo IS NULL AND logo_type IS NULL) OR
                   (logo IS NOT NULL AND logo_type IS NOT NULL
                    AND logo_type IN ('image/png', 'image/jpeg')
                    AND octet_length(logo) BETWEEN 1 AND 1048576))
        );
        INSERT INTO workspace_branding DEFAULT VALUES;
        GRANT SELECT, UPDATE ON workspace_branding TO prat_runtime;
    """)


def downgrade():
    op.execute("DROP TABLE workspace_branding")
