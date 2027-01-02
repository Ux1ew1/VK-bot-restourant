import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.booking import guest_action
from app.intake import Intake, request_engine
from app.models import BookingRequest, Event
from datetime import date, datetime, timedelta
from app.polza import MOSCOW, Intent, Polza
from app.ports import FakeVK
from app.vk import handle
from test_polza import completion


@pytest.fixture
def intake(tmp_path, monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setenv("BOT_DB_PATH", str(tmp_path / "requests.db"))
    engine = request_engine()

    def reply(request):
        return completion(["booking"], name="Анна", day="2099-12-12", time="19:30",
                          guests=3, preorder=False)

    with httpx.Client(transport=httpx.MockTransport(reply)) as client:
        yield Intake(engine, 7, Polza(client, "test"), FakeVK())
    engine.dispose()


def submit(bot, event_id=1):
    message = dict(id=event_id, peer_id=9, from_id=9, text="Анна +79001234567")
    handle(dict(type="message_new", group_id=7, object=dict(message=message)), 7, bot.channel, bot)


def status(bot):
    with Session(bot.engine) as db:
        return db.scalars(select(BookingRequest.status)).one()


def test_auto_accept_after_restart(intake, monkeypatch):
    now = 1000
    monkeypatch.setattr("app.intake.time.time", lambda: now)
    submit(intake)
    submit(intake)
    assert len(intake.channel.sent) == 1
    assert "10 минут" in intake.channel.sent[0][1]
    bot = Intake(intake.engine, 7, Polza(intake.dialogue.client, "test"), FakeVK())
    now += 599
    bot.tick()
    assert status(bot) == "pending" and not bot.channel.sent
    now += 1
    bot.tick()
    bot.tick()
    assert status(bot) == "accepted"
    assert len(bot.channel.sent) == 1 and "принята" in bot.channel.sent[0][1]
    bot.receive(9, "Отмените, пожалуйста, мою бронь!", 2)
    assert status(bot) == "cancelled"


def test_confirm_and_cancel(intake):
    submit(intake)
    intake.receive(10, "Подтверждаю", 2)
    assert status(intake) == "pending"
    intake.receive(9, "Да, всё верно!", 3)
    assert status(intake) == "accepted"
    assert "принята" in intake.channel.sent[-1][1]
    intake.receive(9, "Отмена брони", 4)
    intake.receive(9, "Подтверждаю", 5)
    assert status(intake) == "cancelled"


def test_edit_and_cancel(intake, monkeypatch):
    now = 1000
    monkeypatch.setattr("app.intake.time.time", lambda: now)
    submit(intake)
    now += 500
    intake.receive(9, "Анна +79001234568", 2)
    now += 101
    intake.tick()
    assert status(intake) == "pending"
    intake.receive(9, "Хочу отменить бронь", 3)
    now += 600
    intake.tick()
    assert status(intake) == "cancelled"
    assert "отменена" in intake.channel.sent[-1][1]


def test_failed_summary(intake, monkeypatch):
    def fail(*args, **kwargs):
        raise RuntimeError()

    monkeypatch.setattr(intake.channel, "send", fail)
    with pytest.raises(RuntimeError):
        submit(intake)
    with Session(intake.engine) as db:
        request = db.scalars(select(BookingRequest)).one()
        assert request.status == "review" and request.due_at is None
    intake.channel = FakeVK()
    intake.tick()
    assert status(intake) == "pending"
    assert "10 минут" in intake.channel.sent[0][1]


def test_cancel_by_number(intake):
    submit(intake)
    intake.receive(9, "Подтверждаю", 2)
    submit(intake, 3)
    intake.receive(10, "Отменить заявку №1", 4)
    assert "нет" in intake.channel.sent[-1][1]
    intake.receive(9, "Отменить заявку №1", 5)
    with Session(intake.engine) as db:
        assert db.get(BookingRequest, 1).status == "cancelled"
        assert db.get(BookingRequest, 2).status == "pending"


def test_ambiguous():
    assert guest_action("Да", False) is None
    for text in ["Не отменяйте бронь", "Как отменить бронь?", "Нет", "Да, но на троих"]:
        assert guest_action(text, True) is None


def test_idle_timeout(intake, monkeypatch):
    elapsed = 0
    monkeypatch.setattr("app.polza.monotonic", lambda: elapsed)
    intake.dialogue.remember(9, {"guests": 3})
    intake.dialogue.remember(10, {"guests": 5})
    elapsed = 1799
    intake.receive(9, "Меню", 1)
    elapsed += 1
    intake.tick()
    assert 10 not in intake.dialogue.drafts
    assert intake.dialogue.draft(9) == {"guests": 3}
    elapsed += 1799
    intake.tick()
    assert not intake.dialogue.drafts


def test_midnight_pending(intake, monkeypatch):
    now = datetime(2027, 1, 1, 23, 59, tzinfo=MOSCOW)

    class Clock:
        @staticmethod
        def now(tz):
            return now.astimezone(tz)

    monkeypatch.setattr("app.polza.datetime", Clock)
    monkeypatch.setattr("app.intake.time.time", lambda: now.timestamp())
    submit(intake)
    now += timedelta(minutes=1)

    def parse(text, draft, current):
        assert draft is None
        return Intent(topics=["booking"])

    monkeypatch.setattr(intake.dialogue, "parse", parse)
    intake.receive(9, "Хочу столик", 2)
    assert intake.dialogue.draft(9) == {}
    assert status(intake) == "pending"
    now += timedelta(minutes=9)
    intake.tick()
    assert status(intake) == "accepted"
    assert intake.dialogue.draft(9) == {}


def test_restart_commands(intake):
    submit(intake)
    intake.receive(9, "Начать заново!", 2)
    intake.receive(9, "Меню", 3)
    assert intake.dialogue.draft(9) is None
    assert status(intake) == "pending"
    intake.receive(9, "Новая бронь", 4)
    assert "имя" in intake.channel.sent[-1][1]
    assert intake.dialogue.draft(9) == {}
    intake.receive(9, "Да", 5)
    assert status(intake) == "pending"
    intake.receive(9, "Отменить заявку №1", 6)
    assert status(intake) == "cancelled"
    assert intake.dialogue.draft(9) is not None


def test_admin_reset(intake, monkeypatch):
    monkeypatch.setenv("VK_ADMIN_IDS", "11")
    submit(intake)
    intake.dialogue.remember(10, {"guests": 2})
    intake.receive(10, "/reset 9", 2)
    assert intake.dialogue.draft(9)
    intake.receive(11, "/reset 9", 3)
    intake.receive(9, "Меню", 4)
    assert intake.dialogue.draft(9) is None
    assert intake.dialogue.draft(10) == {"guests": 2}
    assert status(intake) == "pending"


def test_separate_requests(intake):
    submit(intake)
    intake.receive(9, "Новая бронь", 2)
    submit(intake, 3)
    with Session(intake.engine) as db:
        assert list(db.scalars(select(BookingRequest.status))) == ["pending", "pending"]
    intake.receive(9, "Подтверждаю", 4)
    assert intake.dialogue.draft(9) is None


def test_menu_during_booking(intake):
    draft = {"name": "Анна", "guests": 3}
    intake.dialogue.remember(9, draft.copy())
    for event_id, (message, expected) in enumerate([
        ("Меню", ("menu",)),
        ("Скиньте меню для выбора блюд", ("menu",)),
        ("Меню в PDF", ("pdf:menu",)),
        ("Пришлите барную карту файлом", ("pdf:bar",)),
        ("Пришлите барную карту", ("bar",)),
        ("Можно кофейную карту?", ("coffee",)),
        ("Пришлите всё меню", ("menu", "bar", "coffee")),
    ], start=1):
        intake.receive(9, message, event_id)
        assert intake.channel.documents[-1] == (9, expected)
        assert intake.dialogue.draft(9) == draft


def test_profile_and_approximate_time(intake):
    intake.dialogue.remember(9, {})
    intake.channel.names[9] = "Иван"
    intake.receive(9, "На моё", 1)
    assert intake.dialogue.draft(9) == {"name": "Иван"}
    assert "телефона" in intake.channel.sent[-1][1]
    intake.dialogue.remember(9, dict(name="Иван", phone="+79000000000", day="2099-12-12"))
    for event_id, (message, expected) in enumerate([
        ("После обеда", "После обеда"),
        ("После 3 где-то", "Подойдёт 15:30"),
        ("После 3", "ответьте «да»"),
    ], start=2):
        intake.receive(9, message, event_id)
        assert expected in intake.channel.sent[-1][1]
        assert "time" not in intake.dialogue.draft(9)
    intake.receive(9, "Да", 5)
    assert "Сколько" in intake.channel.sent[-1][1]
    draft = intake.dialogue.draft(9)
    assert draft["time"] == "15:30" and "_suggested" not in draft and "_afternoon" not in draft


def test_profile_unavailable_and_time_correction(intake):
    intake.dialogue.remember(9, {})
    intake.receive(9, "На мое имя", 1)
    assert "Не удалось получить имя" in intake.channel.sent[-1][1]
    assert "name" not in intake.dialogue.draft(9)
    intake.dialogue.remember(9, dict(name="Анна", phone="+79000000000", day="2099-12-12"))
    intake.receive(9, "После трёх", 2)
    intake.receive(9, "Нет", 3)
    assert "_suggested" not in intake.dialogue.draft(9)
    intake.receive(9, "В 16:45", 4)
    assert intake.dialogue.draft(9)["time"] == "16:45"


@pytest.mark.parametrize("stage", ["before", "timer", "confirm", "accepted"])
def test_closure(intake, stage):
    if stage != "before":
        submit(intake)
    if stage == "accepted":
        intake.receive(9, "Подтверждаю", 2)
    with Session(intake.engine) as db, db.begin():
        db.add(Event(venue_id=intake.venue_id, start=date(2099, 12, 12), end=date(2099, 12, 12),
                     closed=True, message="Спецобслуживание"))
        if stage == "timer":
            db.get(BookingRequest, 1).due_at = 0
    if stage == "before":
        submit(intake)
        with Session(intake.engine) as db:
            assert db.scalar(select(BookingRequest)) is None
    elif stage == "accepted":
        intake.tick()
        assert status(intake) == "accepted"
        return
    else:
        if stage == "timer":
            intake.tick()
        else:
            intake.receive(9, "Подтверждаю", 2)
        assert status(intake) == "blocked"
    assert "Спецобслуживание" in intake.channel.sent[-1][1]
