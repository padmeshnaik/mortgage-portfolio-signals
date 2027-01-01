"""Alembic is always online and always uses the migration role."""

from alembic import context

from risklens.storage.connection import database
from risklens.storage.schema_current import metadata

engine = database("migrator")
with engine.connect() as connection:
    context.configure(connection=connection, target_metadata=metadata)
    with context.begin_transaction():
        context.run_migrations()
engine.dispose()
