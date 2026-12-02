from alembic import op

revision = "0015"
down_revision = "0014"


def upgrade():
    op.execute("""
        ALTER TABLE people ADD COLUMN first_name text, ADD COLUMN last_name text,
            ADD COLUMN personal_number text, ADD COLUMN unit text;
        GRANT UPDATE (first_name, last_name, personal_number, unit) ON people TO prat_runtime;
    """)


def downgrade():
    op.execute("""
        ALTER TABLE people DROP COLUMN first_name, DROP COLUMN last_name,
            DROP COLUMN personal_number, DROP COLUMN unit;
    """)
