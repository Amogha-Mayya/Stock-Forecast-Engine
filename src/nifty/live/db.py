"""Live record. Every table is append-only, enforced by database triggers, so a
forecast cannot be edited, deleted or quietly replaced, even by this code.

SQLite locally (``data/live.sqlite``), PostgreSQL when ``DATABASE_URL`` is set.
"""

from __future__ import annotations

import os
from datetime import date, datetime

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    create_engine,
    event,
    text,
)
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from nifty.config import PROJECT_ROOT


class Base(DeclarativeBase):
    pass


class ForecastRow(Base):
    __tablename__ = "forecasts"
    __table_args__ = (UniqueConstraint("model_version", "symbol", "target_date"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    model_version: Mapped[str] = mapped_column(String(64))
    symbol: Mapped[str] = mapped_column(String(32))
    made_on: Mapped[date] = mapped_column(Date)
    target_date: Mapped[date] = mapped_column(Date, index=True)
    mean: Mapped[float] = mapped_column(Float)
    sigma: Mapped[float] = mapped_column(Float)
    lower_80: Mapped[float] = mapped_column(Float)
    upper_80: Mapped[float] = mapped_column(Float)
    recorded_at_utc: Mapped[datetime] = mapped_column(DateTime)


class ScoreRow(Base):
    __tablename__ = "scores"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    forecast_id: Mapped[int] = mapped_column(ForeignKey("forecasts.id"), unique=True)
    status: Mapped[str] = mapped_column(String(16))  # scored | void | no_data
    realised_return: Mapped[float | None] = mapped_column(Float, nullable=True)
    covered: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    qlike: Mapped[float | None] = mapped_column(Float, nullable=True)
    scored_at_utc: Mapped[datetime] = mapped_column(DateTime)


class CommitmentRow(Base):
    """The private half of commit-reveal: file content and salt stay here until the
    reveal; only the hash is published."""

    __tablename__ = "commitments"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    target_date: Mapped[date] = mapped_column(Date, unique=True)
    content: Mapped[str] = mapped_column(Text)
    salt: Mapped[str] = mapped_column(String(64))
    sha256: Mapped[str] = mapped_column(String(64))
    created_at_utc: Mapped[datetime] = mapped_column(DateTime)


class RevealRow(Base):
    __tablename__ = "reveals"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    commitment_id: Mapped[int] = mapped_column(ForeignKey("commitments.id"), unique=True)
    revealed_at_utc: Mapped[datetime] = mapped_column(DateTime)


APPEND_ONLY = ["forecasts", "scores", "commitments", "reveals"]

_PG_FUNCTION = """
CREATE OR REPLACE FUNCTION nifty_append_only() RETURNS trigger AS $$
BEGIN RAISE EXCEPTION 'table % is append-only', TG_TABLE_NAME; END;
$$ LANGUAGE plpgsql
"""


def _install_triggers(engine: Engine) -> None:
    with engine.begin() as conn:
        if engine.dialect.name == "postgresql":
            conn.execute(text(_PG_FUNCTION))
        for t in APPEND_ONLY:
            for op in ("UPDATE", "DELETE"):
                name = f"{t}_no_{op.lower()}"
                if engine.dialect.name == "sqlite":
                    conn.execute(
                        text(
                            f"CREATE TRIGGER IF NOT EXISTS {name} BEFORE {op} ON {t} "
                            f"BEGIN SELECT RAISE(ABORT, '{t} is append-only'); END"
                        )
                    )
                elif engine.dialect.name == "postgresql":
                    conn.execute(text(f"DROP TRIGGER IF EXISTS {name} ON {t}"))
                    conn.execute(
                        text(
                            f"CREATE TRIGGER {name} BEFORE {op} ON {t} "
                            "FOR EACH ROW EXECUTE FUNCTION nifty_append_only()"
                        )
                    )


def default_url() -> str:
    url = os.environ.get("DATABASE_URL")
    if url:
        return url.replace("postgres://", "postgresql+psycopg://", 1).replace(
            "postgresql://", "postgresql+psycopg://", 1
        )
    path = PROJECT_ROOT / "data" / "live.sqlite"
    path.parent.mkdir(parents=True, exist_ok=True)
    return f"sqlite:///{path}"


def get_engine(url: str | None = None) -> Engine:
    engine = create_engine(url or default_url())
    if engine.dialect.name == "sqlite":

        @event.listens_for(engine, "connect")
        def _fk_on(dbapi_conn, _record):  # type: ignore[no-untyped-def]
            dbapi_conn.execute("PRAGMA foreign_keys=ON")

    Base.metadata.create_all(engine)
    _install_triggers(engine)
    return engine
