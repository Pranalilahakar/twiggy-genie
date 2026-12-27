from sqlalchemy import create_engine
from sqlalchemy.orm import declarative_base, sessionmaker
from sqlalchemy.pool import NullPool

from app.config import settings


def create_app_engine(database_url: str, debug: bool, app_env: str):
    engine_options = {
        "pool_pre_ping": True,
        "echo": debug,
    }

    if app_env.casefold() == "production":
        engine_options.update(
            poolclass=NullPool,
            connect_args={
                "prepare_threshold": None,
                "sslmode": "require",
            },
        )

    return create_engine(database_url, **engine_options)


engine = create_app_engine(
    settings.DATABASE_URL,
    debug=settings.DEBUG,
    app_env=settings.APP_ENV,
)

SessionLocal = sessionmaker(
    autocommit=False,
    autoflush=False,
    bind=engine,
)

Base = declarative_base()


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()