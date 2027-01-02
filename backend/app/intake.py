import logging
import os
import re
import threading
import time
from datetime import datetime
from pathlib import Path

import httpx
from alembic import command
from alembic.config import Config
from sqlalchemy import URL, create_engine, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from .booking import cancellation_number, closure, guest_action, next_field, ready, restart_command, review, use_profile
from .models import BookingRequest
from .schedule import AdminChat, admins, calendar, describe, venue_id
from .polza import MOSCOW, Polza
from .ports import Channel


def request_engine():
    root = Path(__file__).resolve().parents[1]
    path = os.getenv("BOT_DB_PATH") or str(root / "aviator.db")
    engine = create_engine(os.getenv("DATABASE_URL") or URL.create("sqlite", database=path),
                           hide_parameters=True)
    config = Config(str(root / "alembic.ini"))
    config.attributes["engine"] = engine
    command.upgrade(config, "head")
    return engine


def accepted(number: int) -> str:
    return f"Спасибо! Заявка №{number} принята."


class Intake:
    """One VK consumer and one timer per running bot."""

    def __init__(self, engine, group: int, dialogue: Polza, channel: Channel):
        self.engine = engine
        self.dialogue = dialogue
        self.channel = channel
        self.lock = threading.Lock()
        self.admin = AdminChat()
        with Session(engine) as db, db.begin():
            self.venue_id = venue_id(db, group)

    def requests(self):
        return select(BookingRequest).where(
            BookingRequest.venue_id == self.venue_id, BookingRequest.channel == "vk"
        )

    def receive(self, peer: int, text: str, event_id: int):
        with self.lock, Session(self.engine, expire_on_commit=False) as db:
            if match := re.fullmatch(r"/reset\s+([1-9][0-9]{0,9})", text.strip(), re.I):
                if peer in admins(db, self.venue_id):
                    self.dialogue.drafts.pop(int(match[1]), None)
                    answer = "Черновик гостя очищен. Заявки сохранены."
                else:
                    answer = "Команда доступна только администраторам."
                self.channel.send(peer, answer, event_id)
                return
            response = self.admin.respond(db, self.venue_id, peer, text, datetime.now(MOSCOW))
            if response:
                self.channel.send(peer, response, event_id)
                return
            query = self.requests().where(BookingRequest.external_user == str(peer))
            latest = db.scalar(query.order_by(BookingRequest.id.desc()))
            number = cancellation_number(text)
            if number is not None:
                target = db.scalar(query.where(BookingRequest.id == number))
                if target is None or target.status not in ("pending", "accepted", "review"):
                    self.channel.send(peer, "Такой активной заявки нет.", event_id)
                    return
                if self.dialogue.linked(peer, target.id):
                    self.dialogue.drafts.pop(peer, None)
                self.cancel(target, event_id)
                db.commit()
                self.channel.send(peer, f"Заявка №{number} отменена.", event_id)
                return
            if latest and latest.last_event is not None and latest.last_event >= event_id:
                return
            if restart := restart_command(text):
                self.dialogue.drafts.pop(peer, None)
                answer = "Черновик очищен. Ранее отправленные заявки сохранены."
                if restart == "new":
                    self.dialogue.remember(peer, {})
                    answer += " " + review({}, self.dialogue.contacts)
                self.channel.send(peer, answer, event_id)
                return
            pending = (latest if latest and latest.status in ("pending", "review")
                       and self.dialogue.linked(peer, latest.id) else None)
            before = self.dialogue.draft(peer)
            action = guest_action(text, pending is not None and pending.status == "pending")
            if before and before.get("_suggested") and action == "confirm":
                action = None
            if action:
                target = pending if before is not None else latest
                answer = self.act(db, peer, action, target, before, event_id)
                db.commit()
                self.channel.send(peer, answer, event_id)
                return

            profile_name = None
            if before is not None and next_field(before) == "name" and use_profile(text):
                profile_name = self.channel.first_name(peer)
            documents = []
            answer = self.dialogue.reply(text, peer=peer, events=calendar(db, self.venue_id),
                                         profile_name=profile_name, documents=documents)
            after = self.dialogue.draft(peer)
            if before is after:
                self.channel.send(peer, answer, event_id, documents=documents)
                return
            if after is None or next_field(after):
                if pending and after is not None:
                    pending.status = "superseded"
                    pending.due_at = None
                    pending.last_event = event_id
                db.commit()
                self.channel.send(peer, answer, event_id, documents=documents)
                return

            # Start the review period only once VK has accepted the summary.
            request = pending or BookingRequest(
                venue_id=self.venue_id, channel="vk", external_user=str(peer)
            )
            request.answers = after
            request.last_event = event_id
            request.status = "review"
            request.due_at = None
            db.add(request)
            db.commit()
            self.dialogue.remember(peer, after, request.id)
            self.send_review(db, request, answer, documents)

    def send_review(self, db, request, answer, documents=()):
        answer += f"\nДля отмены именно этой заявки напишите «Отменить заявку №{request.id}»."
        self.channel.send(int(request.external_user), answer, request.last_event, documents=documents)
        request.status = "pending"
        request.due_at = time.time() + 600
        db.commit()

    @staticmethod
    def cancel(request, event_id):
        request.status = "cancelled"
        request.notify = False
        request.due_at = None
        request.last_event = event_id

    def act(self, db, peer, action, latest, draft, event_id):
        if draft is not None and (not latest or latest.status not in ("pending", "review")):
            if action == "confirm":
                return "Сначала заполните все данные заявки."
            self.dialogue.drafts.pop(peer, None)
            return "Заявка отменена."
        if not latest or latest.status not in ("pending", "accepted", "review"):
            return "Активной заявки нет."
        if action == "cancel":
            self.cancel(latest, event_id)
            answer = f"Заявка №{latest.id} отменена."
        elif latest.status == "accepted":
            return "Нет заявки, ожидающей подтверждения."
        elif conflict := closure(calendar(db, self.venue_id), latest.answers):
            latest.status = "blocked"
            latest.due_at = None
            if self.dialogue.linked(peer, latest.id):
                self.dialogue.remember(peer, {k: v for k, v in latest.answers.items() if k != "day"})
            return describe(conflict) + " Выберите другую дату или время."
        elif latest.status != "pending" or not ready(latest.answers, datetime.now(MOSCOW)):
            return "Проверьте дату и время и уточните данные заявки."
        else:
            latest.status = "accepted"
            answer = accepted(latest.id)
            latest.notify = False
            latest.due_at = None
            latest.last_event = event_id
        self.dialogue.drafts.pop(peer, None)
        return answer

    def tick(self):
        with self.lock, Session(self.engine, expire_on_commit=False) as db:
            self.dialogue.prune()
            due = self.requests().where(
                BookingRequest.status == "pending", BookingRequest.due_at <= time.time()
            )
            for request in db.scalars(due).all():
                if closure(calendar(db, self.venue_id), request.answers):
                    request.status = "blocked"
                else:
                    request.status = "accepted" if ready(request.answers, datetime.now(MOSCOW)) else "expired"
                request.due_at = None
                request.notify = True
                peer = int(request.external_user)
                if not self.dialogue.linked(peer, request.id):
                    continue
                if request.status == "blocked":
                    answers = request.answers.copy()
                    answers.pop("day", None)
                    self.dialogue.remember(peer, answers)
                else:
                    self.dialogue.drafts.pop(peer, None)
            db.commit()
            for request in db.scalars(self.requests().where(BookingRequest.status == "review")).all():
                peer = int(request.external_user)
                if closure(calendar(db, self.venue_id), request.answers):
                    request.status = "blocked"
                    if self.dialogue.linked(peer, request.id):
                        self.dialogue.drafts.pop(peer)
                    request.notify = True
                    db.commit()
                    continue
                if not ready(request.answers, datetime.now(MOSCOW)):
                    request.status = "expired"
                    if self.dialogue.linked(peer, request.id):
                        self.dialogue.drafts.pop(peer)
                    db.commit()
                    continue
                try:
                    self.send_review(db, request, review(request.answers, self.dialogue.contacts))
                except (httpx.HTTPError, RuntimeError, KeyError, ValueError) as error:
                    logging.warning("VK review: %s", type(error).__name__)
            for request in db.scalars(self.requests().where(BookingRequest.notify)).all():
                answer = accepted(request.id) if request.status == "accepted" else (
                    "Время визита прошло. Укажите новую дату и время."
                )
                if request.status == "blocked":
                    conflict = closure(calendar(db, self.venue_id), request.answers)
                    answer = (describe(conflict) if conflict else "Приём заявок был закрыт.") + " Выберите другую дату или время."
                try:
                    self.channel.send(int(request.external_user), answer, -request.id)
                except (httpx.HTTPError, RuntimeError, KeyError, ValueError) as error:
                    logging.warning("VK notification: %s", type(error).__name__)
                    continue
                request.notify = False
                db.commit()

    def start(self):
        def run():
            while True:
                try:
                    self.tick()
                except SQLAlchemyError as error:
                    logging.warning("Request timer: %s", type(error).__name__)
                time.sleep(1)

        threading.Thread(target=run, daemon=True, name="booking-timer").start()
