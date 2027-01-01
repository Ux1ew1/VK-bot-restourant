from typing import Protocol, Sequence


class Channel(Protocol):
    def first_name(self, peer: int) -> str | None: ...

    def send(self, peer: int, text: str, event_id: int, *, documents: Sequence[str] = ()) -> None: ...


class AIProvider(Protocol):
    def reply(self, text: str, *, peer: int) -> str: ...


class BookingGateway(Protocol):
    def submit(self, request_id: int) -> str: ...


class FakeVK:
    def __init__(self):
        self.sent = []
        self.names = {}
        self.documents = []

    def first_name(self, peer: int) -> str | None:
        return self.names.get(peer)

    def send(self, peer: int, text: str, event_id: int, *, documents=()) -> None:
        if documents:
            self.documents.append((peer, tuple(documents)))
        self.sent.append((peer, text, event_id))


class FakePolza:
    def reply(self, text: str, *, peer: int = 0) -> str:
        return "Тестовый режим. Бронь не создана."
