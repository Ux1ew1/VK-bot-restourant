import re
from functools import lru_cache
from io import BytesIO
from math import ceil
from pathlib import Path

import pypdfium2 as pdf


DIRECTORY = Path(__file__).resolve().parents[1] / "menus"
MENUS = {
    "menu": ("Основное меню", "MENU_URL"),
    "bar": ("Барная карта", "BAR_URL"),
    "coffee": ("Кофейная карта", "COFFEE_URL"),
}


PDF_REQUEST = re.compile(r"\b(?:в\s+формате\s+|в\s+)?(?:pdf|пдф|пдфом|файлом|файл)\b", re.I)


def menu_photos(topic: str) -> tuple[bytes, ...]:
    path = DIRECTORY / f"{topic}.pdf"
    return _render(path, path.stat().st_mtime_ns, path.stat().st_size)


@lru_cache(maxsize=3)
def _render(path: Path, modified: int, size: int) -> tuple[bytes, ...]:
    images = []
    with pdf.PdfDocument(path) as document:
        for page in document:
            width, height = page.get_size()
            # The original PDFs stack equal-height sheets on a single tall page.
            count = ceil(height / width / 2.5)
            step = height / count
            scale = min(1440 / width, 3500 / step)
            for index in range(count):
                crop = (0, (count - index - 1) * step, 0, index * step)
                bitmap = page.render(scale=scale, crop=crop)
                try:
                    with bitmap.to_pil() as image, BytesIO() as data:
                        image.convert("RGB").save(data, "JPEG", quality=94, subsampling=0)
                        images.append(data.getvalue())
                finally:
                    bitmap.close()
            page.close()
    if not images:
        raise ValueError("Empty menu")
    return tuple(images)


def menu_request(text: str) -> list[str]:
    """Handle standalone requests even if the model is unavailable."""
    words = " ".join(PDF_REQUEST.sub(" ", text).lower().replace("ё", "е").split()).strip(" .!?,")
    words = re.sub(r"\b(?:пожалуйста|пришлите|пришли|покажите|покажи|можно|скиньте|скинь|отправьте|отправь|посмотреть|ваше|вашу)\b", "", words)
    words = " ".join(words.split()).strip(" ,")
    if not words and PDF_REQUEST.search(text):
        return ["menu"]
    if words in {"все меню", "все карты", "все меню и карты", "полное меню", "меню целиком"}:
        return list(MENUS)
    topics = []
    for part in re.split(r"\s*,\s*|\s+и\s+", words):
        if part in {"меню", "основное меню", "меню ресторана", "меню кухни", "меню для выбора блюд"}:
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
