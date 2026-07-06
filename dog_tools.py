"""Инструменты агента: факты и картинки собак."""

from __future__ import annotations

import base64
import logging
import os
from dataclasses import dataclass

from dotenv import load_dotenv
from haystack.tools import Tool
from openai import OpenAI

from breed_images import fetch_breed_image_url
from http_client import http_get

logger = logging.getLogger(__name__)

DOG_FACT_URL = "https://dog-api.kinduff.com/api/facts"
CAT_FACT_URL = "https://catfact.ninja/fact"
DOG_IMAGE_API_URL = "https://random.dog/woof.json"

_pending_photo_url: str | None = None


@dataclass
class DogImageResult:
    image_url: str
    description: str
    breed_query: str = ""

    def as_tool_text(self) -> str:
        header = f"Запрос: {self.breed_query}\n" if self.breed_query else ""
        return f"{header}Фото: {self.image_url}\n\n{self.description}"


def consume_pending_photo_url() -> str | None:
    """Возвращает URL последнего фото для отправки в Telegram и сбрасывает его."""
    global _pending_photo_url
    url = _pending_photo_url
    _pending_photo_url = None
    return url


def fetch_random_cat_fact() -> str:
    """Возвращает случайный факт о кошках (catfact.ninja)."""
    response = http_get(CAT_FACT_URL, timeout=15)
    response.raise_for_status()
    fact = response.json().get("fact")
    if not fact:
        return "Не удалось получить факт о кошках."
    return f"Случайный факт о кошках: {fact}"


def fetch_random_dog_fact() -> str:
    """Возвращает случайный факт о собаках."""
    response = http_get(DOG_FACT_URL, timeout=15)
    response.raise_for_status()
    facts = response.json().get("facts") or []
    if not facts:
        return "Не удалось получить факт о собаках."
    return f"Случайный факт о собаках: {facts[0]}"


def _fetch_random_dog_image_url() -> str:
    api_url = os.getenv("DOG_IMAGE_API_URL", DOG_IMAGE_API_URL).strip()
    response = http_get(api_url, timeout=15)
    response.raise_for_status()
    payload = response.json()
    image_url = payload.get("url") or payload.get("message")
    if not image_url:
        raise RuntimeError("random.dog не вернул URL изображения.")
    return image_url


def _resolve_image_url(breed_query: str | None) -> tuple[str, str]:
    query = (breed_query or "").strip()
    if query:
        return fetch_breed_image_url(query)
    return _fetch_random_dog_image_url(), "random"


def _image_to_data_url(image_url: str) -> str:
    """Скачивает картинку и кодирует в data URL для OpenAI Vision."""
    response = http_get(image_url, timeout=30)
    response.raise_for_status()
    content_type = response.headers.get("Content-Type", "image/jpeg").split(";")[0]
    encoded = base64.b64encode(response.content).decode("ascii")
    return f"data:{content_type};base64,{encoded}"


def fetch_and_describe_dog_image(breed_query: str = "") -> DogImageResult:
    """Загружает фото собаки (случайное или по породе) и описывает через OpenAI Vision."""
    load_dotenv(override=True)

    image_url, search_term = _resolve_image_url(breed_query or None)
    vision_input = _image_to_data_url(image_url)

    breed_hint = ""
    if breed_query.strip():
        breed_hint = (
            f"Пользователь просил породу или тип: «{breed_query}» "
            f"(источник поиска: {search_term}). "
            "Подтверди, соответствует ли собака запросу. "
        )

    model = os.getenv("OPENAI_VISION_MODEL", os.getenv("OPENAI_CHAT_MODEL", "gpt-4o-mini"))
    client_kwargs: dict[str, str] = {"api_key": os.environ["OPENAI_API_KEY"]}
    base_url = os.getenv("OPENAI_BASE_URL")
    if base_url:
        client_kwargs["base_url"] = base_url

    client = OpenAI(**client_kwargs)
    vision_response = client.chat.completions.create(
        model=model,
        messages=[
            {
                "role": "user",
                "content": [
                    {
                        "type": "text",
                        "text": (
                            f"{breed_hint}"
                            "На фото собака. Определи породу (или наиболее вероятную), "
                            "кратко опиши внешность и дай короткую историю происхождения породы. "
                            "Ответ на русском, структурированно: Порода, Описание, История."
                        ),
                    },
                    {"type": "image_url", "image_url": {"url": vision_input}},
                ],
            }
        ],
        max_tokens=600,
    )

    description = vision_response.choices[0].message.content or "Не удалось описать изображение."
    return DogImageResult(
        image_url=image_url,
        description=description,
        breed_query=breed_query.strip(),
    )


def describe_dog_image(breed_query: str = "") -> str:
    """Haystack Tool: фото + описание породы (случайное или по запросу)."""
    global _pending_photo_url
    result = fetch_and_describe_dog_image(breed_query=breed_query)
    _pending_photo_url = result.image_url
    return result.as_tool_text()


def build_dog_tools() -> list[Tool]:
    return [
        Tool(
            name="cat_fact",
            description=(
                "Получить случайный интересный факт о кошках из внешнего API. "
                "Используй, когда пользователь просит факт о кошках или котах."
            ),
            parameters={"type": "object", "properties": {}, "required": []},
            function=fetch_random_cat_fact,
        ),
        Tool(
            name="dog_fact",
            description=(
                "Получить случайный интересный факт о собаках из внешнего API. "
                "Используй, когда пользователь просит факт о собаках."
            ),
            parameters={"type": "object", "properties": {}, "required": []},
            function=fetch_random_dog_fact,
        ),
        Tool(
            name="dog_image_breed",
            description=(
                "Получить фото собаки и описать породу через OpenAI Vision. "
                "Для конкретной породы или типа передай breed_query на русском или английском: "
                "сеттер, спаниель, лабрадор, охотничья порода по пернатым и т.д. "
                "Если порода не указана — вернётся случайное фото."
            ),
            parameters={
                "type": "object",
                "properties": {
                    "breed_query": {
                        "type": "string",
                        "description": (
                            "Порода или описание типа собаки от пользователя. "
                            "Примеры: setter, сеттер, охотничья порода по пернатым, спаниель. "
                            "Оставь пустым только для полностью случайного фото."
                        ),
                    }
                },
                "required": [],
            },
            function=describe_dog_image,
        ),
    ]
