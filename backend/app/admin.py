import os
import secrets
from urllib.parse import unquote
from datetime import date, datetime
import re
import httpx

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field, PositiveInt
from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import BookingRequest, Event, Venue
from .polza import MOSCOW, Polza
from .schedule import DAY, INSTRUCTION, EventData, admins, calendar, parse_command


def authorize(request: Request, response: Response):
    response.headers["Cache-Control"] = "no-store"
    if request.headers.get("X-Aviator") != "panel":
        raise HTTPException(403)
    password = os.getenv("ADMIN_PASSWORD", "")
    if password:
        supplied = unquote(request.headers.get("Authorization", ""))
        if not secrets.compare_digest(supplied.encode(), ("Bearer " + password).encode()):
            raise HTTPException(401)
    elif not (
        os.getenv("LOCAL_PANEL") == "1"
        and request.client and request.client.host in ("127.0.0.1", "::1")
        and request.url.hostname in ("127.0.0.1", "localhost")
    ):
        raise HTTPException(403)
    if not request.app.state.venue:
        raise HTTPException(503)


router = APIRouter(prefix="/api/admin", dependencies=[Depends(authorize)])


@router.get("")
def dashboard(request: Request):
    venue = request.app.state.venue
    with Session(request.app.state.requests) as db:
        bookings = db.scalars(select(BookingRequest).where(
            BookingRequest.venue_id == venue
        ).order_by(BookingRequest.id.desc()))
        return {
            "today": datetime.now(MOSCOW).date(),
            "admins": admins(db, venue),
            "events": [
                {"id": event.id, **{key: getattr(event, key) for key in EventData.model_fields}}
                for event in calendar(db, venue)
            ],
            "bookings": [
                dict(id=row.id, status=row.status, answers=row.answers, channel=row.channel,
                     user=row.external_user, due=row.due_at)
                for row in bookings
            ],
        }


class Instruction(BaseModel):
    text: str = Field(min_length=1, max_length=1000)
    selected: date


@router.post("/preview")
def preview(data: Instruction):
    today = datetime.now(MOSCOW).date()
    text = data.text.strip()
    simple = INSTRUCTION.search(text)
    if simple and "?" not in text:
        command = text
        if not DAY.search(text) and not re.search(r"\d|через|следующ|понедель|вторник|среду|четверг|пятниц|суббот|воскресен", text, re.I):
            command = f"{data.selected:%d.%m.%Y} {text}"
        try:
            return parse_command(command, today)
        except (ValueError, OverflowError):
            pass

    key = os.getenv("POLZA_API_KEY", "").strip()
    if not key:
        raise HTTPException(422)
    prompt = (
        f"Сегодня {today} в Москве. Выбранная дата {data.selected}. "
        "Из сообщения управляющего извлеки одно событие ресторана. Ответ только JSON. "
        "start и end — даты YYYY-MM-DD включительно. Если даты нет, используй выбранную. "
        "Для одного дня end равен start. since и until — время HH:MM или оба null на весь день. "
        "При указании только начала заполни since и оставь until null, это означает до конца дня. "
        "Бронь под закрытие зала означает closed=true. Число гостей передай в guests, "
        "если не указано — null. Не включай число гостей в публичный текст. "
        "closed — true только при закрытии или запрете заявок, иначе false. "
        "message — короткий текст для гостя по-русски, только факты из сообщения. "
        "Не добавляй условий, инструкций администратору и внутренних данных. "
        "Если это вопрос, удаление, неоднозначное время или нет события, верни {}."
    )
    try:
        with httpx.Client() as client:
            result = Polza(client, key).complete(prompt, text)
        return EventData.model_validate_json(result)
    except (httpx.HTTPError, KeyError, TypeError, IndexError):
        raise HTTPException(503) from None
    except ValueError:
        raise HTTPException(422) from None


def find_event(db, venue, number):
    event = db.get(Event, number)
    if not event or event.venue_id != venue:
        raise HTTPException(404)
    return event


@router.post("/events")
@router.put("/events/{number}")
def save_event(request: Request, data: EventData, number: int | None = None):
    venue = request.app.state.venue
    with Session(request.app.state.requests) as db, db.begin():
        event = find_event(db, venue, number) if number is not None else Event(venue_id=venue)
        for key, value in data.model_dump().items():
            setattr(event, key, value)
        db.add(event)
        db.flush()
        return {"id": event.id}


@router.delete("/events/{number}")
def delete_event(request: Request, number: int):
    with Session(request.app.state.requests) as db, db.begin():
        db.delete(find_event(db, request.app.state.venue, number))
    return {"ok": True}


class Access(BaseModel):
    ids: list[PositiveInt] = Field(max_length=100)


@router.put("/admins")
def update_access(request: Request, data: Access):
    with Session(request.app.state.requests) as db, db.begin():
        venue = db.get(Venue, request.app.state.venue)
        venue.settings = {**venue.settings, "admins": sorted(set(data.ids))}
    return {"ok": True}
