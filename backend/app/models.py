from datetime import date

from sqlalchemy import BigInteger, ForeignKey, JSON, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column
from .db import Base


class Venue(Base):
    __tablename__ = "venues"
    id: Mapped[int] = mapped_column(primary_key=True)
    settings: Mapped[dict] = mapped_column(JSON)


class Question(Base):
    __tablename__ = "questions"
    __table_args__ = (UniqueConstraint("venue_id", "code"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    venue_id: Mapped[int] = mapped_column(ForeignKey("venues.id"))
    code: Mapped[str]
    prompt: Mapped[str]
    required: Mapped[bool]
    position: Mapped[int]


class BookingRequest(Base):
    __tablename__ = "booking_requests"
    id: Mapped[int] = mapped_column(primary_key=True)
    venue_id: Mapped[int] = mapped_column(ForeignKey("venues.id"))
    channel: Mapped[str]
    external_user: Mapped[str]
    answers: Mapped[dict] = mapped_column(JSON)
    status: Mapped[str] = mapped_column(server_default="legacy")
    due_at: Mapped[float | None] = mapped_column(index=True)
    notify: Mapped[bool] = mapped_column(server_default="0")
    last_event: Mapped[int | None] = mapped_column(BigInteger)


class Event(Base):
    __tablename__ = "events"
    id: Mapped[int] = mapped_column(primary_key=True)
    venue_id: Mapped[int] = mapped_column(ForeignKey("venues.id"))
    start: Mapped[date]
    end: Mapped[date]
    since: Mapped[str | None]
    until: Mapped[str | None]
    message: Mapped[str]
    closed: Mapped[bool]
    guests: Mapped[int | None]
