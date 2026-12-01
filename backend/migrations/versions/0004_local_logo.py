from alembic import op
from sqlalchemy import text

from app.logo_storage import load_logo, save_logo

revision = "0004"
down_revision = "0003"


def upgrade():
    db = op.get_bind()
    op.execute("ALTER TABLE workspace_branding ADD COLUMN logo_key text")
    logo = db.execute(text("SELECT logo FROM workspace_branding WHERE id")).scalar_one()
    if logo is not None:
        db.execute(text("UPDATE workspace_branding SET logo_key = :key WHERE id"),
                   {"key": save_logo(logo)})
    op.execute("""
        ALTER TABLE workspace_branding DROP COLUMN logo;
        ALTER TABLE workspace_branding ADD CONSTRAINT workspace_branding_logo_key_check CHECK (
            (logo_key IS NULL AND logo_type IS NULL) OR
            (logo_key IS NOT NULL AND logo_key ~ '^[a-f0-9]{64}$'
                AND logo_type IS NOT NULL AND logo_type IN ('image/png', 'image/jpeg'))
        );
    """)


def downgrade():
    db = op.get_bind()
    op.execute("ALTER TABLE workspace_branding ADD COLUMN logo bytea")
    key = db.execute(text("SELECT logo_key FROM workspace_branding WHERE id")).scalar_one()
    if key is not None:
        db.execute(text("UPDATE workspace_branding SET logo = :logo WHERE id"),
                   {"logo": load_logo(key)})
    op.execute("""
        ALTER TABLE workspace_branding DROP COLUMN logo_key;
        ALTER TABLE workspace_branding ADD CHECK (
            (logo IS NULL AND logo_type IS NULL) OR
            (logo IS NOT NULL AND logo_type IS NOT NULL
                AND logo_type IN ('image/png', 'image/jpeg')
                AND octet_length(logo) BETWEEN 1 AND 1048576)
        );
    """)
