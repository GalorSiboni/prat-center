from alembic import context
from sqlalchemy import create_engine
from sqlalchemy.pool import NullPool

from app.config import migration_url

engine = create_engine(
    migration_url().replace("postgresql://", "postgresql+psycopg://", 1),
    poolclass=NullPool,
)
with engine.connect() as connection:
    context.configure(connection=connection)
    with context.begin_transaction():
        context.run_migrations()
