from datetime import date, datetime, timezone

from sqlalchemy import (Boolean, Date, DateTime, ForeignKey, Integer, String, create_engine, event, inspect, text)
from sqlalchemy.pool import NullPool
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship, sessionmaker

from .config import get_database_url, on_vercel


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)  # stored as naive UTC


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    identifier: Mapped[str] = mapped_column(String(254), unique=True)  # email or username, lower-cased
    password_hash: Mapped[str] = mapped_column(String)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    lists: Mapped[list["TodoList"]] = relationship(cascade="all, delete-orphan", passive_deletes=True)
    sessions: Mapped[list["UserSession"]] = relationship(cascade="all, delete-orphan", passive_deletes=True)


class UserSession(Base):
    __tablename__ = "sessions"
    token_hash: Mapped[str] = mapped_column(String, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime)


class TodoList(Base):
    __tablename__ = "lists"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(100))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    items: Mapped[list["Item"]] = relationship(cascade="all, delete-orphan", passive_deletes=True)
    members: Mapped[list["ListMember"]] = relationship(cascade="all, delete-orphan", passive_deletes=True)


class ListMember(Base):
    """Someone a list is shared with. The owner is TodoList.user_id, not a row here."""
    __tablename__ = "list_members"
    list_id: Mapped[int] = mapped_column(ForeignKey("lists.id", ondelete="CASCADE"), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class Item(Base):
    __tablename__ = "items"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    list_id: Mapped[int] = mapped_column(ForeignKey("lists.id", ondelete="CASCADE"), index=True)
    text: Mapped[str] = mapped_column(String(500))
    done: Mapped[bool] = mapped_column(Boolean, default=False)
    due_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    position: Mapped[int] = mapped_column(Integer, default=0)  # manual order inside the list
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


def make_engine(url: str | None = None):
    """Connects to DATABASE_URL (from .env or the environment). The app does not
    start without one. Tests may pass a URL directly."""
    url = url or get_database_url()
    if url.startswith("postgres://"):
        url = "postgresql://" + url[len("postgres://"):]
    if url.startswith("postgresql://"):
        url = "postgresql+psycopg2://" + url[len("postgresql://"):]
    options = {"pool_pre_ping": True}
    if on_vercel():
        # Serverless: each invocation is short-lived, and Supabase's pooler already
        # pools connections, so do not hold any open between requests.
        options = {"poolclass": NullPool}
    engine = create_engine(url, **options)
    if engine.dialect.name == "sqlite":
        @event.listens_for(engine, "connect")
        def _fk(dbapi_conn, _):
            dbapi_conn.execute("PRAGMA foreign_keys=ON")
    return engine


# Columns added after the first release. create_all() only creates missing tables, so
# databases made earlier get these added here. Safe to run on every start.
ADDED_COLUMNS = {"items": {"due_date": "DATE", "position": "INTEGER"}}


def upgrade_schema(engine):
    postgres = engine.dialect.name == "postgresql"
    with engine.begin() as conn:
        for table, columns in ADDED_COLUMNS.items():
            existing = {c["name"] for c in inspect(conn).get_columns(table)}
            for name, ddl in columns.items():
                if name not in existing:
                    guard = "IF NOT EXISTS " if postgres else ""  # two instances may start together
                    conn.execute(text(f'ALTER TABLE "{table}" ADD COLUMN {guard}{name} {ddl}'))
        conn.execute(text("UPDATE items SET position = id WHERE position IS NULL"))


def init_db(engine):
    # Creates missing tables and adds columns introduced by later releases. For bigger
    # schema changes, move to Alembic migrations (see README).
    Base.metadata.create_all(engine)
    upgrade_schema(engine)
    if engine.dialect.name == "postgresql":
        # Supabase exposes the public schema through its own REST API. Row Level
        # Security with no policies blocks that route completely; this app connects
        # as the table owner, which is not affected.
        with engine.begin() as conn:
            for table in Base.metadata.tables:
                conn.execute(text(f'ALTER TABLE "{table}" ENABLE ROW LEVEL SECURITY'))
    return sessionmaker(engine, expire_on_commit=False)
