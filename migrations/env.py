from alembic import context
from app.db import database_engine


def migrate(connection):
    context.configure(connection=connection)
    with context.begin_transaction():
        context.run_migrations()


if "connection" in context.config.attributes:
    migrate(context.config.attributes["connection"])
else:
    engine = database_engine()
    with engine.connect() as connection:
        migrate(connection)
    engine.dispose()
