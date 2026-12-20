from alembic import context
from sqlalchemy import create_engine, pool

from backend.core.config import settings
from backend.models import metadata

if context.is_offline_mode():
    context.configure(url=settings.database_url, target_metadata=metadata)
    with context.begin_transaction():
        context.run_migrations()
else:
    migration_engine = create_engine(settings.database_url, poolclass=pool.NullPool)
    with migration_engine.connect() as connection:
        context.configure(connection=connection, target_metadata=metadata)
        with context.begin_transaction():
            context.run_migrations()
