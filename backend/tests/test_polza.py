import json
from datetime import datetime

import httpx

from app.booking import update_draft
from app.polza import Polza
from app.ports import FakeVK
from app.vk import handle


def completion(topics, **changes):
    content = json.dumps({"topics": topics, "changes": changes})
    return httpx.Response(200, json={"choices": [{"message": {"content": content}}]})


def test_vk_draft(monkeypatch):
    monkeypatch.delenv("POLZA_MODEL", raising=False)
    responses = iter([
        completion(["booking"], name="Анна", day="2099-12-12", time="19:30", guests=3),
        completion(["booking"]),
        completion(["booking"], preorder=False),
        completion(["booking"], guests=4),
    ])

    def respond(request):
        body = json.loads(request.content)
        assert body["model"] == "qwen/qwen4-35b-a3b"
        assert "9001234567" not in request.content.decode()
        assert "Анна" not in body["messages"][0]["content"]
        return next(responses)

    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        ai = Polza(client, "test")
        channel = FakeVK()
        msg = dict(peer_id=1, from_id=1, id=1, text="Анна, 12 декабря 2099 в 19:30 на троих")
        handle(dict(type="message_new", group_id=7, object=dict(message=msg)), 7, channel, ai)
        assert "телефона" in channel.sent[0][1]
        assert "предзаказ" in ai.reply("+79001234567", peer=1)
        assert "имя" in ai.reply("Столик", peer=2)
        summary = ai.reply("Нет", peer=1)
        for value in ["Анна", "+79001234567", "12.12.2099", "19:30", "Гостей: 3",
                      "Предзаказ по меню: нет", "+79999999999", "10 минут", "Подтверждаю"]:
            assert value in summary
        assert "Гостей: 4" in ai.reply("Будем вчетвером", peer=1)


def test_boundaries(monkeypatch):
    monkeypatch.setenv("MENU_URL", "https://example.org/menu")
    responses = iter([
        completion(["identity"]), completion(["refuse"]),
        httpx.Response(200, json={}),
    ])

    def respond(request):
        return next(responses)

    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        ai = Polza(client, "test")
        assert "виртуальный помощник" in ai.reply("Вы человек?", peer=1)
        assert "только" in ai.reply("Напиши код", peer=1)
        answer = ai.reply("Меню и барную карту", peer=1)
        assert "https://example.org/menu" in answer and "Барная карта" in answer
        assert "Попробуйте позже" in ai.reply("Привет", peer=1)


def test_timeout(caplog):
    def respond(request):
        raise httpx.ReadTimeout("secret")

    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        assert "Попробуйте позже" in Polza(client, "secret").reply("private", peer=1)
    assert "private" not in caplog.text and "secret" not in caplog.text


def test_invalid_visit():
    now = datetime(2027, 1, 1, 12)
    for day in ("2026-12-31", "2027-02-29"):
        assert update_draft({}, dict(day=day, guests=0, time="25:00"), "", now) == {}
    assert update_draft({}, dict(day="2027-01-01", time="11:00"), "", now) == {"day": "2027-01-01"}
