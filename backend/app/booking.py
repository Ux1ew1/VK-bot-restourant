import re
from datetime import date, datetime, time, timedelta

from .models import Event, Question


def missing_questions(questions: list[Question], answers: dict[str, str]) -> list[str]:
    return [q.code for q in sorted(questions, key=lambda q: (q.position, q.code))
            if q.required and not answers.get(q.code, "").strip()]


QUESTIONS = {
    "name": "На какое имя оформить заявку?",
    "phone": "Укажите, пожалуйста, контактный номер телефона.",
    "day": "На какую дату вы планируете визит?",
    "time": "К какому времени вас ждать?",
    "guests": "Сколько будет гостей?",
    "preorder": "Планируете предзаказ по меню?",
}

PHONE = re.compile(r"(?<!\d)(?:\+?[78](?:[ ()-]*\d){10}|\+?\d(?:[ ()-]*\d){9,14})(?!\d)")
NAME = re.compile(r"[^\W\d_]+(?:[ '’-][^\W\d_]+)*")


def use_profile(text: str) -> bool:
    words = " ".join(text.lower().replace("ё", "е").split()).strip(" .!,")
    return bool(re.fullmatch(
        r"(?:(?:оформите|давайте|можно) )?(?:на мое(?: имя)?|на меня|мое имя|"
        r"(?:возьмите )?(?:имя )?из (?:профиля|вк)|как в (?:вк|профиле))(?:,? пожалуйста)?",
        words,
    ))


def time_reply(draft: dict, text: str, now: datetime, events) -> tuple[str | None, str | None]:
    """Return an exact choice or a clarification. Suggestions stay outside the visit time."""
    words = " ".join(text.lower().replace("ё", "е").split()).strip(" .!,")
    proposed = draft.get("_suggested")
    if proposed and words in {"да", "давайте", "подойдет", "да подойдет", "да, подойдет",
                              "хорошо", "ок", "верно", "подтверждаю"}:
        return proposed, None
    if proposed and words in {"нет", "не подходит", "нет, спасибо"}:
        draft.pop("_suggested")
        return None, "Хорошо, укажите удобное время в часах и минутах."
    if words in {"после обеда", "послеобеденное время", "днем", "во второй половине дня"}:
        draft.pop("_suggested", None)
        draft["_afternoon"] = True
        return None, "После обеда — во сколько примерно? Например, в 15:00 или 16:30."
    match = re.fullmatch(
        r"(?:(где-то после|после|около|примерно в|примерно|в|к) )?"
        r"(\d{1,2}|трех|три|четырех|четыре|пяти|пять)(?:[:.](\d{2}))?"
        r"(?: (?:часа|часов))?(?: (дня|вечера|утра|ночи))?( где-то| примерно)?", words
    )
    if not match:
        return None, None
    prefix, value, minutes, period, approximate = match.groups()
    numbers = {"трех": 3, "три": 3, "четырех": 4, "четыре": 4, "пяти": 5, "пять": 5}
    hour = int(value) if value.isdigit() else numbers[value]
    minute = int(minutes or 0)
    if hour > 23 or minute > 59:
        return None, "Укажите время в 24-часовом формате, например 16:30."
    explicit_hour = hour >= 12 or hour == 0 or value.startswith("0")
    if 1 <= hour < 12 and (period in ("дня", "вечера") or (
        not period and not value.startswith("0") and (draft.get("_afternoon") or not minutes)
    )):
        hour += 12
    point = datetime.combine(date.fromisoformat(draft["day"]), time(hour, minute), tzinfo=now.tzinfo)
    after = prefix in ("после", "где-то после")
    if not after and not approximate and prefix not in ("около", "примерно", "примерно в") and (
        minutes or period or explicit_hour
    ):
        return point.strftime("%H:%M"), None
    candidate = point + timedelta(minutes=30) if after else point
    previous = draft.pop("_suggested", None)
    proposed = candidate.strftime("%H:%M")
    if candidate.date() != point.date():
        return None, "Уточните, пожалуйста, дату и время визита после полуночи."
    if candidate <= now:
        return None, f"На выбранную дату {proposed} уже прошло. Укажите более позднее время или другую дату."
    if conflict := closure(events, {**draft, "time": proposed}):
        return None, f"В {proposed} ресторан закрыт. {conflict.message}. Какое другое время вам удобно?"
    draft["_suggested"] = proposed
    if previous == proposed:
        return None, f"Если вам подходит {proposed}, ответьте «да». Или укажите точное время."
    return None, f"Подойдёт {proposed}? Если удобнее другое время, напишите его."


def update_draft(draft: dict, changes: dict, message: str, now: datetime) -> dict:
    result = draft.copy()
    for field, value in changes.items():
        if value is None:
            result.pop(field, None)
        else:
            result[field] = value
    phone = PHONE.search(message)
    if phone:
        result["phone"] = phone.group()
    if "name" in changes and "name" in result:
        name = result["name"]
        if name.casefold() not in message.casefold() or not NAME.fullmatch(name) or use_profile(name):
            del result["name"]
    if result.get("guests", 1) < 1:
        del result["guests"]
    if "day" in result:
        try:
            day = date.fromisoformat(result["day"])
            if day < now.date():
                del result["day"]
        except ValueError:
            del result["day"]
    if "time" in result:
        try:
            visit = time.fromisoformat(result["time"])
            if visit.strftime("%H:%M") != result["time"] or (
                result.get("day") == now.date().isoformat() and visit <= now.time()
            ):
                del result["time"]
        except ValueError:
            del result["time"]
    if "time" in result or result.get("day") != draft.get("day"):
        result.pop("_suggested", None)
        result.pop("_afternoon", None)
    return result


def next_field(draft: dict) -> str | None:
    return next((field for field in QUESTIONS if field not in draft), None)


def review(draft: dict, contacts: str) -> str:
    field = next_field(draft)
    if field:
        return QUESTIONS[field]
    day = date.fromisoformat(draft["day"]).strftime("%d.%m.%Y")
    preorder = "да" if draft["preorder"] else "нет"
    return (
        "Спасибо! Проверьте данные для бронирования в «Авиаторе».\n"
        f"Имя: {draft['name']}\nТелефон: {draft['phone']}\n"
        f"Дата: {day}\nВремя: {draft['time']}\n"
        f"Гостей: {draft['guests']}\nПредзаказ по меню: {preorder}\n\n"
        "Заявка будет принята автоматически через 10 минут. "
        "Чтобы подтвердить данные сразу, напишите «Подтверждаю». "
        "Для отмены напишите «Отменить бронь».\n"
        f"Телефон ресторана: {contacts}."
    )


def restart_command(text: str) -> str | None:
    words = " ".join(text.casefold().split()).strip(".! ")
    if words in {"начать заново", "начать сначала", "сбросить диалог", "/reset"}:
        return "reset"
    if words in {"новая бронь", "новая заявка", "новое бронирование"}:
        return "new"
    return None


def guest_action(text: str, pending: bool) -> str | None:
    words = " ".join(text.lower().replace("ё", "е").replace(",", " ").split()).strip(".! ")
    if "?" in words:
        return None
    words = re.sub(r"\b(?:пожалуйста|спасибо|здравствуйте|добрый день|добрый вечер)\b", "", words)
    words = " ".join(words.split()).strip(".! ")
    if re.fullmatch(
        r"(?:я )?(?:хочу |прошу |нужно |давайте )?"
        r"(?:отмена|отменить|отменяю|отмени|отмените|снять|снимите|аннулируйте|отменяем)"
        r"(?: (?:мою |мое |нашу )?(?:бронь|брони|броню|заявку|заявки|бронирование|бронирования|заказ))?"
        r"(?: (?:я |мы )?(?:не смогу|не сможем|не получится|передумал|передумала|передумали).*)?",
        words,
    ):
        return "cancel"
    if words in {"бронь отмените", "бронь отменяю", "заявку отмените", "отказываюсь от брони"}:
        return "cancel"
    if re.fullmatch(r"(?:да )?(?:я )?(?:подтверждаю|подтвердить|подтвердите)(?: бронь| заявку| бронирование)?", words):
        return "confirm"
    if pending and words in {"да", "все верно", "да все верно", "все правильно", "верно", "да подтверждаю"}:
        return "confirm"
    return None


def cancellation_number(text: str) -> int | None:
    match = re.fullmatch(r"(.+?)\s*№\s*(\d{1,10})[.! ]*", text.strip())
    if match and guest_action(match[1], False) == "cancel":
        return int(match[2])
    return None


def ready(answers: dict, now: datetime) -> bool:
    return next_field(answers) is None and update_draft(answers, {}, "", now) == answers


def applies(event: Event, day: date, visit: str | None) -> bool:
    return event.start <= day <= event.end and (
        not event.since or visit is None or (event.since <= visit and (not event.until or visit < event.until))
    )


def closure(events: list[Event], answers: dict) -> Event | None:
    if not answers.get("day"):
        return None
    day = date.fromisoformat(answers["day"])
    for event in events:
        if event.closed and (not event.since or answers.get("time")) and applies(event, day, answers.get("time")):
            return event
    return None
