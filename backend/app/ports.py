from typing import Protocol


class Channel(Protocol):
    def send(self, peer: int, text: str, event_id: int) -> None: ...


class AIProvider(Protocol):
    def reply(self, text: str) -> str: ...


class BookingGateway(Protocol):
    def submit(self, request_id: int) -> str: ...


class FakeVK:
    def __init__(self):
        self.sent = []

    def send(self, peer: int, text: str, event_id: int) -> None:
        self.sent.append((peer, text, event_id))


class FakePolza:
    def reply(self, text: str) -> str:
        return "Тестовый режим. Бронь не создана."
