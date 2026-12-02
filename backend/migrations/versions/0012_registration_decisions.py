from alembic import op

revision = "0012"
down_revision = "0011"


def upgrade():
    op.execute("""
        ALTER TABLE admins DROP CONSTRAINT admins_role_check;
        ALTER TABLE admins ADD CONSTRAINT admins_role_check
            CHECK (role IN ('admin', 'viewer', 'creator', 'pending', 'declined'));
    """)


def downgrade():
    op.execute("""
        UPDATE admins SET role = 'pending' WHERE role = 'declined';
        ALTER TABLE admins DROP CONSTRAINT admins_role_check;
        ALTER TABLE admins ADD CONSTRAINT admins_role_check
            CHECK (role IN ('admin', 'viewer', 'creator', 'pending'));
    """)
