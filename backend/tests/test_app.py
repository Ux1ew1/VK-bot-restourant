import os
from io import BytesIO
from PIL import Image
from urllib.parse import parse_qs
import pytest
import httpx
from fastapi.testclient import TestClient
from app.booking import Question, missing_questions
from app.main import app
from app.menus import menu_photos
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


def test_menu_jpegs():
    for topic, count in (("menu", 4), ("bar", 2), ("coffee", 2)):
        pages = menu_photos(topic)
        assert len(set(pages)) == len(pages) == count
        for raw in pages:
            with Image.open(BytesIO(raw)) as page:
                assert page.format == "JPEG" and page.width == 1440 and page.height <= 3500
                page.verify()


@pytest.mark.parametrize("count", [8, 11])
def test_photo_delivery(monkeypatch, count):
    sent, uploads = [], []
    topics = ["menu", "bar", "coffee"]
    if count == 11:
        topics = ["menu"]
        monkeypatch.setattr("app.vk.menu_photos", lambda topic: menu_photos(topic)[:1] * count)

    def respond(request):
        if request.url.host == "upload.example.org":
            assert b'name="photo"' in request.content and b"image/jpeg" in request.content
            uploads.append(request.content.split(b'filename="')[1].split(b'"')[0].decode())
            return httpx.Response(200, json=dict(server=1, hash="hash", photo="payload"))
        data = parse_qs(request.content.decode())
        if request.url.path.endswith("photos.getMessagesUploadServer"):
            assert data["peer_id"] == ["9"]
            result = {"upload_url": "https://upload.example.org/photo"}
        elif request.url.path.endswith("photos.saveMessagesPhoto"):
            assert data["photo"] == ["payload"] and data["hash"] == ["hash"] and data["server"] == ["1"]
            result = [dict(owner_id=-7, id=len(uploads), access_key="test")]
        else:
            assert request.url.path == "/method/messages.send"
            sent.append(data)
            result = 1
        return httpx.Response(200, json={"response": result})

    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        VK(client, "test", "5.199").send(9, "Меню", 1, documents=topics)
    if count == 8:
        assert uploads == [f"{topic}-{i:02}.jpg" for topic in topics
                           for i in range(1, 5 if topic == "menu" else 3)]
    assert len({msg["random_id"][0] for msg in sent}) == len(sent) == (count + 9) // 10
    assert all(len(msg["attachment"][0].split(",")) <= 10 for msg in sent)
    assert ",".join(msg["attachment"][0] for msg in sent) == ",".join(
        f"photo-7_{i}_test" for i in range(1, count + 1))


def test_photo_denied(monkeypatch):
    monkeypatch.delenv("MENU_URL", raising=False)
    sent = []

    def respond(request):
        if request.url.path.endswith("photos.getMessagesUploadServer"):
            return httpx.Response(200, json={"error": {"error_code": 15}})
        assert request.url.path.endswith("messages.send")
        sent.append(parse_qs(request.content.decode()))
        return httpx.Response(200, json={"response": 1})

    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        VK(client, "test", "5.199").send(9, "Основное меню", 1, documents=["menu"])
    assert "attachment" not in sent[0]
    assert sent[0]["message"] == ["Не удалось отправить фотографии «Основное меню»."]


def test_document_delivery(monkeypatch, caplog):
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
            assert data["attachment"] == ["doc-7_1_test,doc-7_4_test"]
            assert "Не удалось прикрепить файл «Барная карта»" in data["message"][0]
            result = 1
        return httpx.Response(200, json={"response": result})

    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        VK(client, "test", "5.199").send(9, "Меню", 1, documents=["pdf:menu", "pdf:bar", "pdf:coffee"])
    assert uploads == [b"menu.pdf", b"bar.pdf", b"bar.pdf", b"coffee.pdf"]
    assert "docs.upload HTTP 503" in caplog.text
    assert "upload.example.org" not in caplog.text


@pytest.mark.parametrize("kind, failure", [
    ("docs", httpx.Response(200, json={"error": "private-detail"})),
    ("photos", httpx.Response(200, json={"photo": "[]"})),
    ("photos", httpx.Response(502)),
])
def test_refresh_upload_url(kind, failure, monkeypatch, caplog):
    monkeypatch.setattr("app.vk.time.sleep", lambda _: None)
    monkeypatch.setattr("app.vk.menu_photos", lambda _: [b"jpeg"])
    calls = []

    def respond(request):
        calls.append(request.url.path)
        if request.url.host == "upload.example.org":
            assert request.headers["connection"] == "close"
        if request.url.path.endswith("getMessagesUploadServer"):
            result = {"upload_url": f"https://upload.example.org/{len(calls)}"}
        elif request.url.path == "/1":
            return failure
        elif request.url.path == "/3":
            return httpx.Response(200, json=dict(file="file", photo="photo", server=1, hash="hash"))
        elif request.url.path.endswith(("docs.save", "photos.saveMessagesPhoto")):
            item = dict(owner_id=-7, id=1)
            result = {"doc": item} if kind == "docs" else [item]
        else:
            assert request.url.path == "/method/messages.send"
            assert "attachment" in parse_qs(request.content.decode())
            result = 1
        return httpx.Response(200, json={"response": result})

    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        VK(client, "test", "5.199").send(9, "test", 1, documents=["pdf:menu" if kind == "docs" else "menu"])
    assert len(calls) == 6 and calls[1:4:2] == ["/1", "/3"]
    assert calls.count("/method/messages.send") == 1
    assert "private-detail" not in caplog.text


@pytest.mark.parametrize("url", ["", "https://example.org/menu.pdf"])
def test_document_permission_denied(monkeypatch, caplog, url):
    monkeypatch.setenv("MENU_URL", url)
    text = f"Основное меню: {url}" if url else "Основное меню"
    sent = []

    def respond(request):
        if request.url.path == "/method/docs.getMessagesUploadServer":
            return httpx.Response(200, json={"error": {"error_code": 15, "error_msg": "private-detail"}})
        assert request.url.path == "/method/messages.send"
        data = parse_qs(request.content.decode())
        assert "attachment" not in data
        sent.append(data["message"][0])
        return httpx.Response(200, json={"response": 1})

    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        VK(client, "private-key", "5.199").send(9, text, 1, documents=["pdf:menu"])
    assert sent == [text if url else "Не удалось прикрепить файл «Основное меню»."]
    assert "docs.getMessagesUploadServer code=15" in caplog.text
    assert "private" not in caplog.text and "Основное меню" not in caplog.text


@pytest.mark.skipif(not os.getenv("DATABASE_URL"), reason="requires migrated database")
def test_health():
    with TestClient(app) as client:
        assert client.get("/api/health").json()["database"] == "ok"
