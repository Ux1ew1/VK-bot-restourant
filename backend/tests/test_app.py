import os
import pytest
import httpx
from fastapi.testclient import TestClient
from app.booking import Question, missing_questions
from app.main import app
from app.vk import VK, FakePolza, handle
from app.ports import FakeVK


def test_questions():
    questions = [Question(code=k, required=req, position=i)
                 for i, (k, req) in enumerate(zip("abcd", [True, False, True, True]))]
    assert missing_questions(questions[::-1], {"a": " ", "c": "ok"}) == ["a", "d"]
    assert missing_questions([], {}) == []


def test_events():
    channel = FakeVK()
    event = dict(type="message_new", group_id=7, object=dict(
        message=dict(peer_id=9, from_id=9, id=1)))
    for e in [event, dict(event, group_id=4), dict(event, type="message_reply")]:
        handle(e, 7, channel, FakePolza())
    event["object"]["message"]["peer_id"] = 2000000001
    handle(event, 7, channel, FakePolza())
    assert channel.sent == [(9, "Тестовый режим. Бронь не создана.", 1)]


def test_send():
    def respond(request):
        assert request.url.path == "/method/messages.send"
        assert b"random_id=3" in request.content
        return httpx.Response(200, json={"response": 1})
    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        VK(client, "test", "5.199").send(2, "demo", 3)


@pytest.mark.skipif(not os.getenv("DATABASE_URL"), reason="requires migrated database")
def test_health():
    with TestClient(app) as client:
        assert client.get("/api/health").json()["database"] == "ok"
