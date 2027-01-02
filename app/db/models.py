"""Database tables: users, their ships and voyages, and the checks made by the voyage monitor."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Optional

from sqlalchemy import (JSON, CheckConstraint, DateTime, ForeignKey, Index, MetaData, String, TypeDecorator,
                        UniqueConstraint)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

ROLES = ("user", "admin")
VOYAGE_STATUSES = ("planned", "active", "completed", "cancelled")


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class UTCDateTime(TypeDecorator):
    """Aware UTC datetimes on every database (SQLite drops the time zone)."""
    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        if value.tzinfo is None:
            raise ValueError("naive datetime")
        return value.astimezone(timezone.utc)

    def process_result_value(self, value, dialect):
        if value is None:
            return None
        return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention={
        "ix": "ix_%(table_name)s_%(column_0_N_name)s", "uq": "uq_%(table_name)s_%(column_0_N_name)s",
        "ck": "ck_%(table_name)s_%(constraint_name)s", "fk": "fk_%(table_name)s_%(column_0_name)s",
        "pk": "pk_%(table_name)s"})
    type_annotation_map = {datetime: UTCDateTime}


class User(Base):
    __tablename__ = "users"
    __table_args__ = (CheckConstraint("role IN ('user', 'admin')", name="role"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(254), unique=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(16), default="user")
    is_active: Mapped[bool] = mapped_column(default=True)
    # Part of every token: raising it makes all tokens issued before invalid.
    token_version: Mapped[int] = mapped_column(default=0)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class Ship(Base):
    __tablename__ = "ships"

    id: Mapped[int] = mapped_column(primary_key=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    name: Mapped[str] = mapped_column(String(100))
    vessel_type: Mapped[str] = mapped_column(String(32))
    dwt: Mapped[Optional[float]]
    power_kw: Mapped[Optional[float]]
    draft_m: Mapped[Optional[float]]
    breadth_m: Mapped[Optional[float]]
    vessel_max_speed_knots: Mapped[Optional[float]]
    # Operating limits, used by the weather risk assessment.
    max_wave_height_m: Mapped[Optional[float]]
    max_wind_speed_ms: Mapped[Optional[float]]
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class Voyage(Base):
    __tablename__ = "voyages"
    __table_args__ = (
        CheckConstraint("status IN ('planned', 'active', 'completed', 'cancelled')", name="status"),
        Index(None, "owner_id", "id"),              # a user's voyages, newest first
        Index(None, "status", "next_check_at"),     # voyages due for a check
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    ship_id: Mapped[int] = mapped_column(ForeignKey("ships.id"), index=True)
    name: Mapped[str] = mapped_column(String(100))
    status: Mapped[str] = mapped_column(String(16), default="planned")
    coordinates: Mapped[list[Any]] = mapped_column(JSON, deferred=True)   # large: loaded only when used
    total_distance_km: Mapped[float]
    planned_speed_knots: Mapped[Optional[float]]
    departure_time: Mapped[datetime]
    eta_hours: Mapped[float]
    fuel_consumption_tonnes: Mapped[Optional[float]]
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    # Monitoring
    next_check_at: Mapped[Optional[datetime]]
    last_checked_at: Mapped[Optional[datetime]]
    risk_level: Mapped[str] = mapped_column(String(16), default="unknown")

    ship: Mapped[Ship] = relationship()


class VoyageCheck(Base):
    __tablename__ = "voyage_checks"
    __table_args__ = (UniqueConstraint("voyage_id", "scheduled_for"),)   # one check per scheduled time

    id: Mapped[int] = mapped_column(primary_key=True)
    voyage_id: Mapped[int] = mapped_column(ForeignKey("voyages.id", ondelete="CASCADE"))
    scheduled_for: Mapped[datetime]
    checked_at: Mapped[datetime] = mapped_column(default=utcnow)
    succeeded: Mapped[bool]
    risk_level: Mapped[str] = mapped_column(String(16))
    alert: Mapped[bool] = mapped_column(default=False)    # the risk rose to high or severe
    weather_status: Mapped[Optional[str]] = mapped_column(String(16))
    risk: Mapped[Optional[dict[str, Any]]] = mapped_column(JSON)
