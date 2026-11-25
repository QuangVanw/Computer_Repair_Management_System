from alembic import context
from flask import current_app

database = current_app.extensions["migrate"].db
options = {"target_metadata": database.metadata, "compare_type": True}

if context.is_offline_mode():
    context.configure(url=database.engine.url, literal_binds=True, **options)
    with context.begin_transaction():
        context.run_migrations()
else:
    with database.engine.connect() as connection:
        context.configure(connection=connection, **options)
        with context.begin_transaction():
            context.run_migrations()