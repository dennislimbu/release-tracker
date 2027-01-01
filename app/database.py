"""Database connection and tables."""

import os
import time
from datetime import UTC, datetime

from sqlalchemy import DateTime, ForeignKey, String, create_engine, select, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column
from sqlalchemy.types import TypeDecorator

from app.passwords import hash_password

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


class User(Base):
    """Someone who can sign in."""

    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(30), unique=True)
    role: Mapped[str] = mapped_column(String(20))
    password_hash: Mapped[str] = mapped_column(String(200))


class Change(Base):
    """One line of history: who changed what, and when. Never edited or deleted."""

    __tablename__ = "changes"

    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(30), index=True)
    release_id: Mapped[int] = mapped_column(ForeignKey("releases.id"))
    release_title: Mapped[str] = mapped_column(String(120))
    field: Mapped[str] = mapped_column(String(30))
    old_value: Mapped[str] = mapped_column(String(120))
    new_value: Mapped[str] = mapped_column(String(120))
    changed_at: Mapped[datetime] = mapped_column(UTCDateTime, default=now)


def add_first_team_lead(db: Session) -> None:
    """Give a new system one account. Terraform creates its password."""
    password = os.getenv("TEAM_LEAD_PASSWORD")
    if password and db.scalar(select(User).limit(1)) is None:
        db.add(User(username="teamlead", role="team lead", password_hash=hash_password(password)))
        db.commit()


def prepare_database(attempts: int = 30) -> None:
    """Wait for the database, then create missing tables and the first account."""
    for attempt in range(1, attempts + 1):
        try:
            with engine.begin() as connection:
                if engine.dialect.name == "postgresql":
                    # Two copies of the app start together. This lock lets one
                    # create the tables while the other waits.
                    connection.execute(text("SELECT pg_advisory_xact_lock(1)"))
                Base.metadata.create_all(connection)
                with Session(connection) as session:
                    add_first_team_lead(session)
            return
        except OperationalError:
            if attempt == attempts:
                raise
            time.sleep(2)


def get_session():
    with Session(engine) as session:
        yield session
