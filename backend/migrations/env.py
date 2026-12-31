from alembic import context
from settings import database

with database().connect() as connection:
    import os
    from settings import STORE
    if os.getenv("RENDER"):
        connection.exec_driver_sql("CREATE SCHEMA IF NOT EXISTS " + STORE.lower())
        connection.commit()
    context.configure(connection=connection)
    with context.begin_transaction():
        context.run_migrations()
