from datetime import date, datetime

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.booking import closure
from app.main import app
from app.schedule import AdminChat, calendar, describe, parse_command


def test_admin_panel(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "sqlite:///" + str(tmp_path / "panel.db"))
    monkeypatch.setenv("VK_GROUP_ID", "7")
    monkeypatch.setenv("ADMIN_PASSWORD", "test")
    monkeypatch.setenv("VK_ADMIN_IDS", "")
    from app.intake import request_engine
    request_engine().dispose()
    with TestClient(app) as client:
        path = "/api/admin"
        assert client.get(path).status_code == 403
        client.headers.update({"X-Aviator": "panel"})
        assert client.get(path).status_code == 401
        client.headers.update({"Authorization": "Bearer test"})
        hall = {"text": "8 января бронь под закрытие зала на 25 человек с 16:00", "selected": "2027-01-01"}
        proposal = client.post(path + "/preview", json=hall).json()
        assert proposal["message"] == "Закрытие зала"
        assert proposal["closed"] and proposal["guests"] == 25
        assert proposal["since"] == "16:00" and proposal["until"] is None
        event_id = client.post(path + "/events", json=proposal).json()["id"]
        stored = client.get(path).json()["events"][0]
        assert stored == dict(proposal, id=event_id)
        assert client.delete(f"{path}/events/{event_id}").is_success
        command = {"text": "Ресторан закрыт на спецобслуживание", "selected": "2099-12-15"}
        proposal = client.post(path + "/preview", json=command).json()
        assert proposal["start"] == command["selected"] and proposal["closed"]
        assert proposal["message"] == "спецобслуживание"
        assert client.get(path).json()["events"] == []
        command["text"] = "Объявление 12.12.2099 — вход со двора"
        notice = client.post(path + "/preview", json=command).json()
        assert notice["start"] == "2099-12-12" and not notice["closed"]
        number = client.post(path + "/events", json=notice).json()["id"]
        assert client.delete(f"{path}/events/{number}").is_success
        monkeypatch.setenv("POLZA_API_KEY", "test")
        import json
        monkeypatch.setattr("app.admin.Polza.complete", lambda self, prompt, text: json.dumps(notice))
        command["text"] = "Предупреди гостей про вход со двора"
        assert client.post(path + "/preview", json=command).json() == notice
        assert client.put(path + "/admins", json={"ids": [11]}).is_success
        data = dict(start="2099-12-12", end="2099-12-13", since="10:00", until="12:00",
                    closed=True, message="Выходной")
        route = path + "/events"
        assert client.post(route, json=dict(data, until="09:00")).status_code == 422
        number = client.post(route, json=data).json()["id"]
        event_path = f"{route}/{number}"
        with Session(app.state.requests) as db:
            events = calendar(db, app.state.venue)
            assert closure(events, dict(day=data["end"], time="10:00"))
            assert not closure(events, dict(day=data["start"], time="12:00"))
            chat = AdminChat()
            now = datetime(2099, 12, 1)
            def send(peer, text):
                return chat.respond(db, app.state.venue, peer, text, now)
            assert send(12, "Завтра выходной") is None
            assert "дату" in send(11, "Ресторан закрыт на спецобслуживание")
            assert "02.12.2099" in send(11, "Завтра")
            assert send(12, "Сохранить") is None
            assert len(calendar(db, app.state.venue)) == 1
            assert "сохранено" in send(11, "Сохранить")
        edited = next(e for e in client.get(path).json()["events"] if e["id"] == number)
        edited.pop("id")
        assert client.put(event_path, json=dict(edited, closed=False)).is_success
        assert len(client.get(path).json()["events"]) == 2
        assert client.delete(event_path).is_success
        assert client.get(path).json()["events"][0]["message"] == "спецобслуживание"


def test_range():
    event = parse_command("С 3 по 5 января с 9:30 до 16:00 ресторан закрыт на ремонт", date(2027, 1, 1))
    assert event.start.day == 3 and event.end.day == 5
    assert event.since == "09:30" and event.message == "ремонт"
    notice = parse_command("Объявление 12.12 — Новый текст", date(2027, 1, 1))
    assert not notice.closed and notice.message == "Новый текст"


def test_hall_closure():
    today = date(2027, 1, 1)
    text = "8 января бронь под закрытие зала на 25 человек с 16:00"
    event = parse_command(text, today)
    assert event.start == event.end == date(2027, 1, 8)
    assert "25" not in describe(event)
    assert "Гостей: 25" in describe(event, admin=True)
    assert "до конца дня" in describe(event)
    def blocked(day, time):
        return closure([event], {"day": day, "time": time})
    assert not blocked("2027-01-08", "15:59")
    assert blocked("2027-01-08", "16:00")
    assert blocked("2027-01-08", "23:59")
    assert not blocked("2027-01-09", "16:00")
    event = parse_command(text + " до 20:00", today)
    assert blocked("2027-01-08", "19:59")
    assert not blocked("2027-01-08", "20:00")
