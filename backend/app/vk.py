import os
import time
import logging
import httpx
from .ports import AIProvider, Channel, FakePolza


def handle(event: dict, group: int, channel: Channel, ai: AIProvider):
    if event.get("type") != "message_new" or event.get("group_id") != group:
        return
    msg = event["object"]["message"]
    peer = msg["peer_id"]
    if peer <= 0 or peer != msg["from_id"] or msg.get("out"):
        return
    channel.send(peer, ai.reply(msg.get("text", "")), msg["id"] or msg["conversation_message_id"])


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

    def send(self, peer: int, text: str, event_id: int):
        self.call("messages.send", peer_id=peer, message=text, random_id=event_id)


def run():
    group = int(os.environ["VK_GROUP_ID"])
    token = os.environ["VK_TOKEN"]
    if not token or group <= 0:
        raise ValueError("Check VK settings")
    with httpx.Client(timeout=40) as client:
        vk = VK(client, token, os.getenv("VK_API_VERSION", "5.199"))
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
                    handle(event, group, vk, FakePolza())
            except (httpx.HTTPError, RuntimeError, KeyError, ValueError) as error:
                logging.warning("VK retry: %s", type(error).__name__)
                server = None
                time.sleep(5)


if __name__ == "__main__":
    run()
