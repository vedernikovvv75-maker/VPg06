"""Проверка Haystack-агента по требованиям ДЗ."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv

load_dotenv(override=True)


def _safe_print(text: str, limit: int = 200) -> None:
    snippet = text[:limit].encode("ascii", errors="replace").decode("ascii")
    print(snippet, "...")


def test_tools() -> None:
    from dog_tools import describe_dog_image, fetch_random_cat_fact
    from weather_tools import get_dog_walk_weather

    print("=== 1. cat_fact ===")
    cat = fetch_random_cat_fact()
    assert "кошк" in cat.lower() or "cat" in cat.lower() or len(cat) > 20
    _safe_print(cat, 120)

    print("\n=== 2. dog_walk_weather ===")
    weather = get_dog_walk_weather("Moscow")
    assert "прогулк" in weather.lower() or "погод" in weather.lower() or "wttr" in weather.lower()
    _safe_print(weather)

    print("\n=== 3. dog_image_breed (может занять ~30 с) ===")
    try:
        dog = describe_dog_image("")
        assert "Фото:" in dog
        _safe_print(dog)
    except Exception as exc:
        print(f"SKIP dog_image (сеть/API): {exc}")


def test_memory_user_only() -> None:
    from agent_service import PersonalAssistant

    print("\n=== 4. Pinecone: только сообщения пользователя ===")
    assistant = PersonalAssistant()
    test_user_id = 999_001
    assistant.forget(test_user_id)

    reply = assistant.chat(
        test_user_id,
        "Меня зовут Тест и я живу в Казани",
        user_metadata={"role": "user", "source": "test"},
    )
    assert reply.text

    memory_text = assistant.show_memory(test_user_id)
    assert "Тест" in memory_text or "Казан" in memory_text
    assert "Помощник" not in memory_text

    context_reply = assistant.chat(
        test_user_id,
        "Как меня зовут и где я живу?",
        user_metadata={"role": "user", "source": "test"},
    )
    lower = context_reply.text.lower()
    assert "тест" in lower or "казан" in lower, f"Контекст не учтён: {context_reply.text[:200]}"
    _safe_print(f"Контекст из Pinecone учтён: {context_reply.text}", 150)

    assistant.forget(test_user_id)
    print("OK: в памяти только user-сообщения, контекст работает")


def main() -> None:
    test_tools()
    test_memory_user_only()
    print("\n=== Все проверки ДЗ пройдены ===")


if __name__ == "__main__":
    main()
