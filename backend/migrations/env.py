from alembic import context
from sqlalchemy import text

from app.core.config import SCHEMA
from app.db.models import Base
from app.db.session import make_engine

config = context.config


def run():
    engine = make_engine(migration=True)
    with engine.connect() as connection:
        with connection.begin():
            connection.execute(text("SELECT pg_advisory_xact_lock(hashtext(:key))"), {"key": SCHEMA + ":migration"})
            exists = connection.scalar(
                text("SELECT count(*) FROM information_schema.tables WHERE table_schema=:s"), {"s": SCHEMA}
            )
            versioned = connection.scalar(text("SELECT to_regclass(:n)"), {"n": SCHEMA + ".alembic_version"})
            if exists and not versioned:
                raise RuntimeError("Refusing to migrate a nonempty unversioned schema")
            connection.execute(text(f'CREATE SCHEMA IF NOT EXISTS "{SCHEMA}"'))
            context.configure(
                connection=connection,
                target_metadata=Base.metadata,
                version_table_schema=SCHEMA,
                include_schemas=True,
                transactional_ddl=True,
            )
            context.run_migrations()
    engine.dispose()


run()
