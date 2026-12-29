import uuid
from datetime import date, datetime, time, timezone

from sqlalchemy import (
    JSON,
    BigInteger,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    SmallInteger,
    String,
    Time,
    Uuid,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.sql import func

from app.core.database import Base
from app.models.destination import Destination

JSONType = JSON().with_variant(JSONB(), "postgresql")


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Itinerary(Base):
    __tablename__ = "itineraries"
    __table_args__ = (
        CheckConstraint("end_date >= start_date", name="ck_itineraries_dates"),
        CheckConstraint("num_people >= 1", name="ck_itineraries_num_people"),
        CheckConstraint(
            "budget_limit IS NULL OR budget_limit >= 0", name="ck_itineraries_budget_limit"
        ),
        CheckConstraint("estimated_budget >= 0", name="ck_itineraries_estimated_budget"),
        Index("ix_itineraries_user_created", "user_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid, primary_key=True, default=uuid.uuid4, server_default=func.gen_random_uuid()
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    title: Mapped[str] = mapped_column(String(150), nullable=False)
    start_date: Mapped[date] = mapped_column(Date, nullable=False)
    end_date: Mapped[date] = mapped_column(Date, nullable=False)
    num_people: Mapped[int] = mapped_column(
        SmallInteger, nullable=False, default=1, server_default="1"
    )
    budget_limit: Mapped[int | None] = mapped_column(BigInteger)
    estimated_budget: Mapped[int] = mapped_column(
        BigInteger, nullable=False, default=0, server_default="0"
    )
    preferences: Mapped[dict | None] = mapped_column(JSONType)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=_utcnow,
        onupdate=_utcnow,
        server_default=func.now(),
    )

    items: Mapped[list["ItineraryItem"]] = relationship(
        back_populates="itinerary",
        order_by=lambda: [ItineraryItem.day_no, ItineraryItem.sort_order, ItineraryItem.id],
        cascade="all, delete-orphan",
        passive_deletes=True,
    )

    @property
    def num_days(self) -> int:
        return (self.end_date - self.start_date).days + 1


class ItineraryItem(Base):
    __tablename__ = "itinerary_items"
    __table_args__ = (
        CheckConstraint("day_no >= 1", name="ck_itinerary_items_day_no"),
        CheckConstraint("est_cost >= 0", name="ck_itinerary_items_est_cost"),
        CheckConstraint(
            "(start_time IS NULL AND end_time IS NULL) OR "
            "(start_time IS NOT NULL AND end_time IS NOT NULL AND start_time < end_time)",
            name="ck_itinerary_items_time",
        ),
        Index("ix_itinerary_items_itinerary", "itinerary_id", "day_no", "sort_order"),
        Index("ix_itinerary_items_destination", "destination_id"),
        CheckConstraint("source IN ('AUTO', 'MANUAL')", name="ck_itinerary_items_source"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid, primary_key=True, default=uuid.uuid4, server_default=func.gen_random_uuid()
    )
    itinerary_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("itineraries.id", ondelete="CASCADE"), nullable=False
    )
    destination_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("destinations.id", ondelete="CASCADE"), nullable=False
    )
    day_no: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    start_time: Mapped[time | None] = mapped_column(Time)
    end_time: Mapped[time | None] = mapped_column(Time)
    est_cost: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    sort_order: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=0, server_default="0")
    note: Mapped[str | None] = mapped_column(String(300))
    source: Mapped[str] = mapped_column(String(10), nullable=False, default="MANUAL", server_default="MANUAL")
    reason: Mapped[str | None] = mapped_column(String(200))

    itinerary: Mapped[Itinerary] = relationship(back_populates="items")
    destination: Mapped[Destination] = relationship(lazy="joined", viewonly=True)
