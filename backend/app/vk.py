import os
import time
import logging
from pathlib import Path
from dotenv import dotenv_values
import httpx
from sqlalchemy.exc import SQLAlchemyError
from .polza import Polza
from .intake import Intake, request_engine
from .menus import DIRECTORY, MENUS
from .ports import AIProvider, Channel, FakePolza


def handle(event: dict, group: int, channel: Channel, ai: AIProvider | Intake):
    if event.get("type") != "message_new" or event.get("group_id") != group:
        return
    msg = event["object"]["message"]
    peer = msg["peer_id"]
    if peer <= 0 or peer != msg["from_id"] or msg.get("out"):
        return
    event_id = msg["id"] or msg["conversation_message_id"]
    text = msg.get("text", "")
    if isinstance(ai, Intake):
        ai.receive(peer, text, event_id)
    elif isinstance(ai, Polza):
        documents = []
        answer = ai.reply(text, peer=peer, documents=documents)
        channel.send(peer, answer, event_id, documents=documents)
    else:
        channel.send(peer, ai.reply(text, peer=peer), event_id)


class VK:
    def __init__(self, client, token, version):
        self.client = client
        self.auth = dict(access_token=token, v=version)

    def call(self, method, **params):
        response = self.client.post("https://api.vk.com/method/" + method,
                                    data={**self.auth, **params})
        response.raise_for_status()
        data = response.json()
        if "error" in data:
            raise RuntimeError(data["error"]["error_code"])
        return data["response"]

    def first_name(self, peer: int) -> str | None:
        try:
            profile = self.call("users.get", user_ids=peer)[0]
            if profile.get("id") == peer and not profile.get("deactivated"):
                return profile.get("first_name")
        except (httpx.HTTPError, RuntimeError, KeyError, ValueError, IndexError, TypeError) as error:
            logging.warning("VK profile: %s", type(error).__name__)
        return None

    def upload_menu(self, peer: int, topic: str) -> str:
        title, _ = MENUS[topic]
        server = self.call("docs.getMessagesUploadServer", peer_id=peer, type="doc")
        path = DIRECTORY / f"{topic}.pdf"
        with path.open("rb") as stream:
            response = self.client.post(server["upload_url"], files={
                "file": (path.name, stream, "application/pdf")
            })
        response.raise_for_status()
        doc = self.call("docs.save", file=response.json()["file"], title=f"Авиатор — {title}.pdf")["doc"]
        attachment = f"doc{doc['owner_id']}_{doc['id']}"
        if doc.get("access_key"):
            attachment += "_" + doc["access_key"]
        return attachment

    def send(self, peer: int, text: str, event_id: int, *, documents=()):
        attachments = []
        for topic in documents:
            try:
                attachments.append(self.upload_menu(peer, topic))
            except (OSError, httpx.HTTPError, RuntimeError, KeyError, TypeError, ValueError) as error:
                logging.warning("VK document: %s", type(error).__name__)
                label, key = MENUS[topic]
                if not os.getenv(key):
                    text += f"\nНе удалось прикрепить файл «{label}». Повторите запрос чуть позже."
        params = {"attachment": ",".join(attachments)} if attachments else {}
        self.call("messages.send", peer_id=peer, message=text, random_id=event_id, **params)


def run():
    env_file = Path(__file__).resolve().parents[2] / ".env"
    for name, value in dotenv_values(env_file, interpolate=False).items():
        if value and name.startswith(("VK_", "POLZA_", "MENU_URL", "BAR_URL", "COFFEE_URL", "SECOND_PHONE", "BOT_DB_PATH")):
            os.environ.setdefault(name, value)
    group = int(os.environ["VK_GROUP_ID"])
    token = os.environ["VK_TOKEN"]
    if not token or group <= 0:
        raise ValueError("Check VK settings")
    with httpx.Client(timeout=40) as client:
        vk = VK(client, token, os.getenv("VK_API_VERSION", "5.199"))
        key = os.getenv("POLZA_API_KEY", "").strip()
        ai = FakePolza()
        if key:
            ai = Intake(request_engine(), group, Polza(client, key), vk)
            ai.start()
        print("Polza enabled" if key else "Test mode", flush=True)
        server = None
        while True:
            try:
                if not server:
                    server = vk.call("groups.getLongPollServer", group_id=group)
                    print("VK Long Poll connected", flush=True)
                r = client.get(server["server"], params=dict(
                    act="a_check", key=server["key"], ts=server["ts"], wait=25))
                r.raise_for_status()
                batch = r.json()
                if batch.get("failed", 1) != 1:
                    server = None
                    continue
                server["ts"] = batch["ts"]
                for event in batch.get("updates", []):
                    handle(event, group, vk, ai)
            except (httpx.HTTPError, RuntimeError, KeyError, ValueError, SQLAlchemyError) as error:
                logging.warning("VK retry: %s", type(error).__name__)
                server = None
                time.sleep(5)


if __name__ == "__main__":
    run()
