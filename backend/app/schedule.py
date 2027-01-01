from datetime import date, datetime, timedelta
import re
import os

from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import select

from .models import Event, Venue


class EventData(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    start: date
    end: date
    since: str | None = Field(default=None, pattern=r"^(?:[01]\d|2[0-3]):[0-5]\d$")
    until: str | None = Field(default=None, pattern=r"^(?:[01]\d|2[0-3]):[0-5]\d$")
    message: str = Field(min_length=1, max_length=400)
    closed: bool
    guests: int | None = Field(default=None, gt=0, le=2147483647)

    @model_validator(mode="after")
    def interval(self):
        if self.end < self.start:
            raise ValueError("Проверьте даты")
        if self.until and (not self.since or self.since >= self.until):
            raise ValueError("Проверьте часы")
        return self


def venue_id(db, group: int):
    venue = db.scalar(select(Venue).where(Venue.settings["vk_group"].as_integer() == group))
    if venue is None:
        venue = Venue(settings={"vk_group": group, "name": "Авиатор"})
        db.add(venue)
        db.flush()
    return venue.id


def calendar(db, venue: int):
    return db.scalars(select(Event).where(Event.venue_id == venue).order_by(Event.start, Event.id)).all()


def admins(db, venue):
    configured = os.getenv("VK_ADMIN_IDS", "").split(",")
    default = [int(value) for value in configured if value.strip().isdigit()]
    return db.get(Venue, venue).settings.get("admins", default)


def describe(event, *, admin=False):
    dates = event.start.strftime("%d.%m.%Y")
    if event.end != event.start:
        dates += " – " + event.end.strftime("%d.%m.%Y")
    hours = f" с {event.since} до {event.until or 'конца дня'}" if event.since else ""
    label = "Ресторан закрыт" if event.closed else "Объявление"
    count = f" Гостей: {event.guests}." if admin and event.guests else ""
    return f"{dates}{hours}. {label}. {event.message}{count}"


MONTHS = "января февраля марта апреля мая июня июля августа сентября октября ноября декабря".split()
INSTRUCTION = re.compile(
    r"\b(?:закрыть|закрыт|закрываем|закрыти[ея]|выходной|спецобслуживание|объявление|объявить)\b", re.I
)
HALL = re.compile(r"\b(?:бронь\s+|бронирование\s+)?(?:под\s+)?закрыти[ея]\s+(?:всего\s+)?зала\b", re.I)
PARTY = re.compile(r"\b(?:на\s+)?(\d+)\s*(?:человек[а]?|чел|гостей|гостя|гость)\b\.?", re.I)
DAY = re.compile(
    r"\b(?:послезавтра|завтра|сегодня|\d{1,2}(?:[./]\d{1,2}(?:[./]\d{4})?|\s+(?:"
    + "|".join(MONTHS) + r")(?:\s+\d{4})?))\b", re.I
)


def parse_day(value, today):
    value = value.lower()
    relative = ["сегодня", "завтра", "послезавтра"]
    if value in relative:
        return today + timedelta(days=relative.index(value))
    parts = re.split(r"[./\s]+", value)
    month = MONTHS.index(parts[1]) + 1 if parts[1] in MONTHS else int(parts[1])
    year = int(parts[2]) if len(parts) == 3 else today.year
    result = date(year, month, int(parts[0]))
    if len(parts) == 2 and result < today:
        result = result.replace(year=year + 1)
    return result


def parse_command(text: str, today: date):
    month = "|".join(MONTHS)
    text = re.sub(
        rf"\b(\d{{1,2}})\s*(?:по|до|[-–])\s*(\d{{1,2}})\s+({month})(\s+\d{{4}})?\b",
        r"\1 \3\4 по \2 \3\4", text, flags=re.I,
    )
    dates = DAY.findall(text)
    if not 1 <= len(dates) <= 2:
        raise ValueError
    start = parse_day(dates[0], today)
    end = start
    if len(dates) == 2:
        end = parse_day(dates[1], today if dates[1].isalpha() else start)
    hours = re.search(r"(?:[сc]\s*)?(\d{1,2}:\d\d)\s*(?:до|[-–])\s*(\d{1,2}:\d\d)", text, re.I)
    since = until = None
    if hours:
        since, until = [part.zfill(5) for part in hours.groups()]
        text = text[:hours.start()] + text[hours.end():]
    elif beginning := re.search(r"\b[сc]\s*(\d{1,2}:\d\d)\b(?:\s+до конца дня)?", text, re.I):
        since = beginning[1].zfill(5)
        text = text[:beginning.start()] + text[beginning.end():]
        if re.search(r"\bдо\s+\d+\b", text):
            raise ValueError
    if re.search(r"\d:\d|\bс \d+ до \d+", text):
        raise ValueError
    message = DAY.sub(" ", text)
    announcement = re.search(r"\bобъяв(?:ить|ление)\b", text, re.I)
    guests = None
    if announcement:
        message = re.sub(r"\bобъяв(?:ить|ление)\b", " ", message, count=1, flags=re.I)
    else:
        if party := PARTY.search(message):
            guests = int(party[1])
            message = message[:party.start()] + message[party.end():]
        message = HALL.sub("Закрытие зала", message)
        message = re.sub(r"\b(?:ресторан|будет закрыт|закрыть|закрыт|закрываем)\b", " ", message, flags=re.I)
    message = " ".join(message.split()).strip(" ,:–—-")
    if not announcement:
        message = re.sub(r"^(?:(?:с|по|до|на)\s+)+", "", message, flags=re.I).strip(" ,:–—-")
    else:
        message = re.sub(r"^с (?:по|до)\s*", "", message, flags=re.I).strip(" ,:–—-")
    return EventData(start=start, end=end, since=since, until=until, message=message,
                     closed=not announcement, guests=guests)


class AdminChat:
    def __init__(self):
        self.previews = {}
        self.awaiting_day = {}

    def respond(self, db, venue, peer, text, now: datetime):
        if peer not in admins(db, venue):
            return None
        command = text.strip().lower().removeprefix("/")
        if command == "отменить событие":
            self.previews.pop(peer, None)
            self.awaiting_day.pop(peer, None)
            return "Изменения не сохранены."
        if command == "расписание":
            entries = [f"№{e.id} · {describe(e, admin=True)}" for e in calendar(db, venue) if e.end >= now.date()]
            return "\n".join(entries)[:3900] or "Событий пока нет."
        if command == "сохранить" and peer in self.previews:
            expires, event = self.previews.pop(peer)
            if expires <= now:
                return "Изменения не сохранены."
            db.add(Event(venue_id=venue, **event.model_dump()))
            db.commit()
            return "Событие сохранено. " + describe(event, admin=True)
        remove = re.fullmatch(r"удалить событие №?(\d+)", command)
        if remove:
            event = db.get(Event, int(remove[1]))
            if not event or event.venue_id != venue:
                return "Событие не найдено."
            db.delete(event)
            db.commit()
            return "Событие удалено."
        instruction = INSTRUCTION.search(command)
        previous = self.awaiting_day.pop(peer, None)
        if not instruction and previous and previous[0] > now and DAY.search(command):
            text = text + " " + previous[1]
        elif not instruction or "?" in command:
            return None
        self.previews.pop(peer, None)
        if not DAY.search(text):
            self.awaiting_day[peer] = now + timedelta(minutes=10), text
            return "На какую дату? Напишите, например, «завтра» или «12 декабря»."
        try:
            event = parse_command(text.lstrip("/"), now.date())
        except (ValueError, OverflowError):
            return "Примеры: «Завтра ресторан закрыт на спецобслуживание», «Объявление 12.12 с 15:00 до 17:00 — текст»."
        self.previews[peer] = now + timedelta(minutes=10), event
        return describe(event, admin=True) + "\nНапишите «Сохранить» или «Отменить событие»."
