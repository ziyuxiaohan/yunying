from sqlalchemy import create_engine
from sqlalchemy.engine import URL
from sqlalchemy.orm import sessionmaker

from app.core.config import ENV


def make_engine(migration: bool = False):
    user = ENV.get("PGUSER") if migration else (ENV.get("APP_DB_USER") or ENV.get("PGUSER"))
    password = ENV.get("PGPASSWORD") if migration else (ENV.get("APP_DB_PASSWORD") or ENV.get("PGPASSWORD"))
    url = URL.create(
        "postgresql+psycopg",
        username=user,
        password=password,
        host=ENV.get("PGHOST"),
        port=int(ENV.get("PGPORT", "5432")),
        database=ENV.get("PGDATABASE"),
    )
    args = {
        "sslmode": ENV.get("PGSSLMODE", "verify-full"),
        "connect_timeout": 10,
        "application_name": "linlin_migration" if migration else "linlin_app",
        "options": "-c timezone=Asia/Shanghai -c statement_timeout=30000 -c lock_timeout=5000",
    }
    if ENV.get("PGSSLROOTCERT"):
        args["sslrootcert"] = ENV["PGSSLROOTCERT"]
    return create_engine(url, connect_args=args, pool_pre_ping=True, pool_size=4, max_overflow=2, hide_parameters=True)


engine = make_engine()
SessionLocal = sessionmaker(engine, expire_on_commit=False)


def get_db():
    with SessionLocal() as session:
        try:
            yield session
            session.commit()
        except Exception:
            session.rollback()
            raise
