"""Database connection and tables."""

import os
import time
from datetime import UTC, datetime

from sqlalchemy import DateTime, String, create_engine, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column
from sqlalchemy.types import TypeDecorator

# SQLite is used for quick local runs. The cluster sets this to PostgreSQL.
DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./local.db")
engine = create_engine(DATABASE_URL, pool_pre_ping=True)


def now() -> datetime:
    return datetime.now(UTC)


class UTCDateTime(TypeDecorator):
    """Stores every time in UTC, because SQLite does not keep time zones."""

    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, value, dialect):
        return value.astimezone(UTC) if value else None

    def process_result_value(self, value, dialect):
        if value is None:
            return None
        return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


class Base(DeclarativeBase):
    pass


class Release(Base):
    """A planned piece of work: a bug fix, an improvement or documentation."""

    __tablename__ = "releases"

    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(120))
    type: Mapped[str] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(20), default="planned")
    design_approved: Mapped[bool] = mapped_column(default=False)
    frontend_approved: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=now)


class Deployment(Base):
    """One attempt to put a version into an environment."""

    __tablename__ = "deployments"

    id: Mapped[int] = mapped_column(primary_key=True)
    version: Mapped[str] = mapped_column(String(50))
    environment: Mapped[str] = mapped_column(String(30))
    status: Mapped[str] = mapped_column(String(20))
    committed_at: Mapped[datetime] = mapped_column(UTCDateTime)
    deployed_at: Mapped[datetime] = mapped_column(UTCDateTime, default=now)


def prepare_database(attempts: int = 30) -> None:
    """Wait for the database to accept connections, then create missing tables."""
    for attempt in range(1, attempts + 1):
        try:
            with engine.begin() as connection:
                if engine.dialect.name == "postgresql":
                    # Two copies of the app start together. This lock lets one
                    # create the tables while the other waits.
                    connection.execute(text("SELECT pg_advisory_xact_lock(1)"))
                Base.metadata.create_all(connection)
            return
        except OperationalError:
            if attempt == attempts:
                raise
            time.sleep(2)


def get_session():
    with Session(engine) as session:
        yield session
