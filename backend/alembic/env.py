"""Run migrations as the PG* environment's role, in one transaction."""

import logging

from sqlalchemy import create_engine
from sqlalchemy.pool import NullPool

from alembic import context
from app.db.engine import URL
from app.db.models import Base

logging.basicConfig(format="%(levelname)s %(name)s %(message)s")
logging.getLogger("alembic").setLevel(logging.INFO)

if context.is_offline_mode():
    context.configure(url=URL, target_metadata=Base.metadata)
    with context.begin_transaction():
        context.run_migrations()
else:
    engine = create_engine(URL, poolclass=NullPool)
    with engine.connect() as connection:
        context.configure(connection=connection, target_metadata=Base.metadata)
        with context.begin_transaction():
            context.run_migrations()
