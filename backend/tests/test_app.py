import os
from urllib.parse import parse_qs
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


def test_profile():
    def respond(request):
        assert request.url.path == "/method/users.get"
        assert b"user_ids=9" in request.content
        return httpx.Response(200, json={"response": [{"id": 9, "first_name": "Иван"}]})
    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        assert VK(client, "test", "5.199").first_name(9) == "Иван"


def test_document_delivery(monkeypatch):
    monkeypatch.delenv("BAR_URL", raising=False)
    uploads = []
    def respond(request):
        if request.url.host == "upload.example.org":
            assert b"application/pdf" in request.content and b"%PDF-" in request.content
            uploads.append(request.content.split(b'filename="')[1].split(b'"')[0])
            if uploads[-1] == b"bar.pdf":
                return httpx.Response(503)
            return httpx.Response(200, json={"file": "uploaded"})
        data = parse_qs(request.content.decode())
        if request.url.path.endswith("docs.getMessagesUploadServer"):
            assert data["peer_id"] == ["9"]
            result = {"upload_url": "https://upload.example.org/file"}
        elif request.url.path.endswith("docs.save"):
            assert data["file"] == ["uploaded"]
            result = {"doc": {"owner_id": -7, "id": len(uploads), "access_key": "test"}}
        else:
            assert request.url.path == "/method/messages.send"
            assert data["attachment"] == ["doc-7_1_test,doc-7_3_test"]
            assert "Не удалось прикрепить файл «Барная карта»" in data["message"][0]
            result = 1
        return httpx.Response(200, json={"response": result})

    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        VK(client, "test", "5.199").send(9, "Меню", 1, documents=["menu", "bar", "coffee"])
    assert uploads == [b"menu.pdf", b"bar.pdf", b"coffee.pdf"]


@pytest.mark.skipif(not os.getenv("DATABASE_URL"), reason="requires migrated database")
def test_health():
    with TestClient(app) as client:
        assert client.get("/api/health").json()["database"] == "ok"
