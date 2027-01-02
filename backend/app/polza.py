import json
import logging
import os
from collections import OrderedDict
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from time import monotonic

import httpx
from pydantic import BaseModel, ConfigDict, Field

from .booking import NAME, PHONE, applies, closure, next_field, review, time_reply, update_draft, use_profile
from .schedule import describe
from .menus import MENUS, PDF_REQUEST, menu_request

PROMPT = Path(__file__).with_name("aviator.txt").read_text(encoding="utf-8")
MOSCOW = timezone(timedelta(hours=3))
DEFAULT_MODEL = "qwen/qwen4-35b-a3b"


@dataclass
class Draft:
    expires: float
    day: date
    answers: dict
    request_id: int | None = None


class Changes(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    name: str | None = Field(default=None, max_length=80)
    day: str | None = None
    time: str | None = None
    guests: int | None = None
    preorder: bool | None = None


class Intent(BaseModel):
    topics: list[str] = Field(min_length=1)
    changes: Changes = Field(default_factory=Changes)


class Polza:
    def __init__(self, client: httpx.Client, key: str):
        self.client = client
        self.key = key
        self.model = os.getenv("POLZA_MODEL") or DEFAULT_MODEL
        self.drafts: OrderedDict[int, Draft] = OrderedDict()
        self.contacts = ", ".join(filter(None, ["+79999999999", os.getenv("SECOND_PHONE")]))

    def parse(self, text: str, draft: dict | None, now: datetime) -> Intent:
        context = {
            "now": now.isoformat(timespec="minutes"),
            "next": next_field(draft) if draft is not None else None,
            "draft": {k: v for k, v in (draft or {}).items() if k in ("day", "time", "guests", "preorder")},
        }
        prompt = PROMPT + "\n" + json.dumps(context)
        return Intent.model_validate_json(self.complete(prompt, PHONE.sub("[телефон]", text)))

    def complete(self, prompt: str, text: str) -> str:
        response = self.client.post(
            "https://api.polza.ai/api/v1/chat/completions",
            headers={"Authorization": f"Bearer {self.key}"},
            json={
                "model": self.model,
                "messages": [
                    {"role": "system", "content": prompt},
                    {"role": "user", "content": text},
                ],
                "response_format": {"type": "json_object"},
                "temperature": 0,
            },
            timeout=20,
        )
        response.raise_for_status()
        return response.json()["choices"][0]["message"]["content"]

    def prune(self):
        now, today = monotonic(), datetime.now(MOSCOW).date()
        while self.drafts:
            first = next(iter(self.drafts.values()))
            if first.expires > now and first.day == today:
                break
            self.drafts.popitem(last=False)

    def draft(self, peer: int) -> dict | None:
        self.prune()
        entry = self.drafts.get(peer)
        return entry.answers if entry else None

    def linked(self, peer: int, request_id: int) -> bool:
        self.prune()
        return peer in self.drafts and self.drafts[peer].request_id == request_id

    def remember(self, peer: int, answers: dict, request_id: int | None = None):
        self.drafts[peer] = Draft(monotonic() + 1800, datetime.now(MOSCOW).date(), answers, request_id)
        self.drafts.move_to_end(peer)
        if len(self.drafts) > 1000:
            self.drafts.popitem(last=False)

    def reply(self, text: str, *, peer: int, events=(), profile_name: str | None = None,
              documents: list[str] | None = None) -> str:
        now = datetime.now(MOSCOW)
        draft = self.draft(peer)
        if draft is not None and text.strip():
            self.remember(peer, draft, self.drafts[peer].request_id)
        if not text.strip():
            return "Пожалуйста, напишите вопрос текстом."
        field = next_field(draft) if draft is not None else None
        chosen = None
        if field == "time":
            draft = draft.copy()
            chosen, question = time_reply(draft, text, now, events)
            if question:
                self.remember(peer, draft)
                return question
        if requested := menu_request(text):
            intent = Intent(topics=requested)
        elif field == "name" and use_profile(text):
            name = (profile_name or "").strip()
            if not NAME.fullmatch(name) or len(name) > 80:
                return "Не удалось получить имя из VK. Напишите, пожалуйста, ваше имя одним сообщением."
            draft = {**draft, "name": name}
            intent = Intent(topics=["booking"])
        elif chosen:
            intent = Intent(topics=["booking"], changes=Changes(time=chosen))
        elif draft is not None and PHONE.fullmatch(text.strip()):
            intent = Intent(topics=["booking"])
        else:
            try:
                intent = self.parse(text, draft, now)
            except (httpx.HTTPError, ValueError, KeyError, TypeError, IndexError) as error:
                logging.warning("Polza: %s", type(error).__name__)
                return f"Сейчас не получается обработать сообщение. Попробуйте позже или позвоните: {self.contacts}."

        if datetime.now(MOSCOW).date() != now.date():
            self.prune()
            return "Начался новый день. Повторите, пожалуйста, сообщение."
        topics = set(intent.topics)
        if "refuse" in topics:
            return "Могу помочь только с вопросами о ресторане «Авиатор», меню и бронировании."
        if "cancel" in topics:
            return "Для отмены заявки напишите «Отменить бронь»."
        if "confirm" in topics and not intent.changes.model_fields_set:
            return "Для подтверждения данных напишите «Подтверждаю»."
        if "reset" in topics:
            self.drafts.pop(peer, None)
            return "Черновик очищен."

        contact = f"Телефон ресторана: {self.contacts}."
        answers = {
            "hello": "Здравствуйте! Чем помочь с визитом в «Авиатор»?",
            "identity": "Я виртуальный помощник ресторана «Авиатор».",
            "cuisine": "В «Авиаторе» итальянско-европейская кухня.",
            "chef": "Шеф-повар «Авиатора» — Марьяно.",
            "contact": contact,
            "thanks": "Пожалуйста!",
            "unknown": f"Это можно уточнить в ресторане. {contact}",
        }
        lines = [answer for topic, answer in answers.items() if topic in topics]
        if "schedule" in topics or "hello" in topics:
            try:
                day = date.fromisoformat(intent.changes.day) if intent.changes.day else now.date()
            except ValueError:
                return "Уточните, пожалуйста, дату."
            details = [describe(e) for e in events if applies(e, day, intent.changes.time)]
            if "schedule" in topics and not details:
                details = [f"На {day:%d.%m.%Y} особых объявлений нет. Часы работы можно уточнить по телефону: {self.contacts}."]
            lines.extend(details)
        for topic, (label, key) in MENUS.items():
            if topic not in topics:
                continue
            if documents is not None:
                documents.append(f"pdf:{topic}" if PDF_REQUEST.search(text) else topic)
            url = os.getenv(key)
            lines.append(f"{label}: {url}" if url else label)
        if "dates" in topics:
            dates = []
            for i in range(1, 367):
                day = now.date() + timedelta(days=i)
                if not closure(events, {"day": day.isoformat(), "time": (draft or {}).get("time")}):
                    dates.append(day.strftime("%d.%m.%Y"))
                if len(dates) == 3:
                    break
            if dates:
                lines.append(f"Можно рассмотреть {', '.join(dates)}. Наличие мест нужно уточнить в ресторане.")
            else:
                lines.append(contact)
        if "booking" in topics:
            changes = intent.changes.model_dump(exclude_unset=True)
            updated = update_draft(draft or {}, changes, text, now)
            conflict = closure(events, updated)
            if conflict:
                updated.pop("time" if conflict.since else "day", None)
                self.remember(peer, updated)
                return describe(conflict) + " Выберите другую дату или время."
            if updated.get("day"):
                for event in events:
                    if applies(event, date.fromisoformat(updated["day"]), updated.get("time")):
                        lines.append(describe(event))
            self.remember(peer, updated)
            if field == "time" and next_field(updated) == "time":
                lines.append("Уточните, пожалуйста, часы и минуты визита, например 16:30.")
            elif field == "name" and next_field(updated) == "name":
                lines.append("Напишите имя гостя или «на моё», чтобы взять имя из VK.")
            else:
                if field == "name" and profile_name and next_field(updated):
                    lines.append(f"Имя для заявки — {updated['name']}.")
                lines.append(review(updated, self.contacts))
        return "\n".join(lines) or answers["unknown"]
