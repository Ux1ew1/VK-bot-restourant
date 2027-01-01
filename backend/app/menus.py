import re
from pathlib import Path


DIRECTORY = Path(__file__).resolve().parents[1] / "menus"
MENUS = {
    "menu": ("Основное меню", "MENU_URL"),
    "bar": ("Барная карта", "BAR_URL"),
    "coffee": ("Кофейная карта", "COFFEE_URL"),
}


def menu_request(text: str) -> list[str]:
    """Handle standalone requests even if the model is unavailable."""
    words = " ".join(text.lower().replace("ё", "е").split()).strip(" .!?,")
    words = re.sub(r"\b(?:пожалуйста|пришлите|пришли|покажите|покажи|можно|скиньте|скинь|отправьте|отправь|посмотреть|ваше|вашу)\b", "", words)
    words = " ".join(words.split()).strip(" ,")
    if words in {"все меню", "все карты", "все меню и карты", "полное меню", "меню целиком"}:
        return list(MENUS)
    topics = []
    for part in re.split(r"\s*,\s*|\s+и\s+", words):
        if part in {"меню", "основное меню", "меню ресторана", "меню кухни"}:
            topics.append("menu")
        elif part in {"бар", "барное меню", "карта вин", "карту вин"} or re.fullmatch(
            r"(?:барная|барную|винная|винную) карт[ау]", part
        ):
            topics.append("bar")
        elif part in {"кофе", "кофейное меню", "карта кофе", "карту кофе", "чай"} or re.fullmatch(
            r"(?:кофейная|кофейную|чайная|чайную) карт[ау]", part
        ):
            topics.append("coffee")
        else:
            return []
    return topics
