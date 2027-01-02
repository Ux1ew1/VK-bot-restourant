import os
import time
import logging
import zlib
from pathlib import Path
from dotenv import dotenv_values
import httpx
from sqlalchemy.exc import SQLAlchemyError
from .polza import Polza
from .intake import Intake, request_engine
from .menus import DIRECTORY, MENUS, menu_photos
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


class VKError(RuntimeError):
    def __init__(self, method: str, code: int):
        super().__init__(code)
        self.method = method
        self.code = code


def log_failure(operation: str, error: Exception):
    if isinstance(error, VKError):
        logging.warning("VK %s: %s code=%d", operation, error.method, error.code)
    elif isinstance(error, httpx.HTTPStatusError):
        stage = error.response.extensions.get("vk_stage", "long_poll")
        logging.warning("VK %s: %s HTTP %d", operation, stage, error.response.status_code)
    else:
        logging.warning("VK %s: %s", operation, type(error).__name__)


def checked_json(response: httpx.Response, stage: str):
    response.extensions["vk_stage"] = stage
    response.raise_for_status()
    return response.json()


class VK:
    def __init__(self, client, token, version):
        self.client = client
        self.auth = dict(access_token=token, v=version)

    def call(self, method, **params):
        response = self.client.post("https://api.vk.com/method/" + method,
                                    data={**self.auth, **params})
        data = checked_json(response, method)
        if "error" in data:
            raise VKError(method, int(data["error"]["error_code"]))
        return data["response"]

    def first_name(self, peer: int) -> str | None:
        try:
            profile = self.call("users.get", user_ids=peer)[0]
            if profile.get("id") == peer and not profile.get("deactivated"):
                return profile.get("first_name")
        except (httpx.HTTPError, RuntimeError, KeyError, ValueError, IndexError, TypeError) as error:
            logging.warning("VK profile: %s", type(error).__name__)
        return None

    def upload(self, peer: int, kind: str, name: str, content: bytes) -> dict:
        photo = kind == "photos"
        field, mime = ("photo", "image/jpeg") if photo else ("file", "application/pdf")
        params = {} if photo else {"type": "doc"}
        # Refresh the temporary URL on failure. Never retry save/send here.
        for attempt in range(2):
            try:
                server = self.call(f"{kind}.getMessagesUploadServer", peer_id=peer, **params)
                # Do not reuse the upload connection for a different temporary URL.
                response = self.client.post(server["upload_url"], headers={"Connection": "close"},
                                            files={field: (name, content, mime)})
                data = checked_json(response, f"{kind}.upload")
                if not isinstance(data, dict) or "error" in data or not data.get(field):
                    raise ValueError("Invalid upload response")
                if photo and (data["photo"] == "[]" or not data.get("hash") or "server" not in data):
                    raise ValueError("Incomplete photo response")
                return data
            except (httpx.TransportError, httpx.HTTPStatusError, ValueError) as error:
                if attempt:
                    raise
                if isinstance(error, httpx.HTTPStatusError):
                    status = error.response.status_code
                    if status < 500 and status not in (408, 410, 429):
                        raise
                log_failure(f"{kind}.upload retry", error)
                time.sleep(0.5)

    def upload_menu(self, peer: int, topic: str) -> str:
        title, _ = MENUS[topic]
        path = DIRECTORY / f"{topic}.pdf"
        data = self.upload(peer, "docs", path.name, path.read_bytes())
        doc = self.call("docs.save", file=data["file"], title=f"Авиатор — {title}.pdf")["doc"]
        attachment = f"doc{doc['owner_id']}_{doc['id']}"
        if doc.get("access_key"):
            attachment += "_" + doc["access_key"]
        return attachment

    def upload_photo(self, peer: int, name: str, jpeg: bytes) -> str:
        data = self.upload(peer, "photos", name, jpeg)
        photo = self.call("photos.saveMessagesPhoto", server=data["server"],
                          photo=data["photo"], hash=data["hash"])[0]
        attachment = f"photo{photo['owner_id']}_{photo['id']}"
        if photo.get("access_key"):
            attachment += "_" + photo["access_key"]
        return attachment

    def send(self, peer: int, text: str, event_id: int, *, documents=()):
        attachments = []
        for item in documents:
            topic = item.removeprefix("pdf:")
            try:
                if item.startswith("pdf:"):
                    attachments.append(self.upload_menu(peer, topic))
                else:
                    pages = [self.upload_photo(peer, f"{topic}-{i:02}.jpg", jpeg)
                             for i, jpeg in enumerate(menu_photos(topic), 1)]
                    attachments.extend(pages)
            except (OSError, httpx.HTTPError, RuntimeError, KeyError, IndexError, TypeError, ValueError) as error:
                log_failure("document", error)
                label, key = MENUS[topic]
                if not os.getenv(key):
                    message = (f"Не удалось прикрепить файл «{label}»." if item.startswith("pdf:")
                               else f"Не удалось отправить фотографии «{label}».")
                    if not isinstance(error, VKError) or error.code not in (7, 15):
                        message += " Повторите запрос чуть позже."
                    lines = text.split("\n")
                    if label in lines:
                        lines[lines.index(label)] = message
                        text = "\n".join(lines)
                    else:
                        text += "\n" + message
        for offset in range(0, max(1, len(attachments)), 10):
            batch = attachments[offset:offset + 10]
            params = {"attachment": ",".join(batch)} if batch else {}
            # Keep the original id for the reply. VK deduplicates sends by random_id.
            if offset:
                batch_id = (zlib.crc32(f"menu:{peer}:{event_id}:{offset}".encode()) & 0x7fffffff) or 1
            else:
                batch_id = event_id
            self.call("messages.send", peer_id=peer, message=text if not offset else "Меню (продолжение)",
                      random_id=batch_id, **params)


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
                log_failure("retry", error)
                server = None
                time.sleep(5)


if __name__ == "__main__":
    run()
