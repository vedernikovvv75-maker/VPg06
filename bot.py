"""Telegram-бот с Haystack Agent, Pinecone-памятью и инструментами."""

from __future__ import annotations

import logging
import os
import sys
import time
from io import BytesIO
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from dotenv import load_dotenv

import telebot
from telebot import types

from agent_service import PersonalAssistant
from http_client import http_get
from telegram_safe import (
    ResilientTelegramExceptionHandler,
    reply_text_safe,
    send_photo_bytes_safe,
)
from telegram_proxy import prepare_telegram_bot, resolve_proxy_url
from tor_launcher import start_tor_if_needed

logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO"),
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
for noisy_logger in ("pinecone", "httpx", "httpcore", "openai", "urllib3", "haystack"):
    logging.getLogger(noisy_logger).setLevel(logging.WARNING)
logger = logging.getLogger(__name__)

TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
POLLING_ALLOWED_UPDATES = ["message", "callback_query"]

if not TELEGRAM_BOT_TOKEN:
    raise ValueError("TELEGRAM_BOT_TOKEN не найден. Укажите в .env файле.")

bot = telebot.TeleBot(
    TELEGRAM_BOT_TOKEN,
    validate_token=False,
    num_threads=1,
    exception_handler=ResilientTelegramExceptionHandler(),
)
assistant = PersonalAssistant()


def build_display_name(user: types.User) -> str:
    parts = [user.first_name, user.last_name]
    full_name = " ".join(part.strip() for part in parts if part and part.strip())
    if full_name:
        return full_name
    if user.username:
        return f"@{user.username}"
    return f"user_{user.id}"


def user_metadata(message: types.Message) -> dict:
    user = message.from_user
    return {
        "source": "user_message",
        "telegram_id": user.id,
        "username": user.username or "",
        "first_name": user.first_name or "",
        "last_name": user.last_name or "",
        "display_name": build_display_name(user),
        "language_code": user.language_code or "",
    }


def is_rememberable_user_message(message: types.Message) -> bool:
    if not message.text or not message.text.strip():
        return False
    if message.from_user.is_bot:
        return False
    if message.text.strip().startswith("/"):
        return False
    return True


@bot.message_handler(commands=["start"])
def handle_start(message: types.Message) -> None:
    reply_text_safe(
        bot,
        message,
        "Привет! Я умный персональный помощник на Haystack.\n\n"
        "Помню наш диалог и важные факты о тебе в Pinecone (косинусный поиск).\n"
        f"Порог сходства памяти: {assistant.get_similarity_threshold()}\n\n"
        "Могу рассказать факт о кошках или собаках, показать фото собаки с описанием породы "
        "или подсказать погоду для прогулки с собакой.\n\n"
        "Команды:\n"
        "/memory — что я помню\n"
        "/forget — очистить память",
    )


@bot.message_handler(commands=["memory"])
def handle_memory(message: types.Message) -> None:
    context = assistant.show_memory(message.from_user.id)
    reply_text_safe(bot, message, f"Что я помню:\n\n{context}")


@bot.message_handler(commands=["forget"])
def handle_forget(message: types.Message) -> None:
    assistant.forget(message.from_user.id)
    reply_text_safe(bot, message, "Память очищена.")


def send_dog_photo(chat_id: int, image_url: str) -> bool:
    """Скачивает фото напрямую и отправляет байтами в Telegram."""
    response = http_get(image_url, timeout=30)
    response.raise_for_status()
    content = response.content
    if len(content) > 4_500_000:
        logger.warning("large image %s bytes, sending anyway", len(content))
    return send_photo_bytes_safe(bot, chat_id, BytesIO(content))


@bot.message_handler(content_types=["text"])
def handle_text(message: types.Message) -> None:
    if not message.text or message.text.startswith("/"):
        return

    user_id = message.from_user.id
    logger.info(
        "incoming | user=%s | name=%r | text=%r",
        user_id,
        build_display_name(message.from_user),
        message.text,
    )

    try:
        # typing необязателен; при тормозах Tor только замедляет ответ
        metadata = user_metadata(message) if is_rememberable_user_message(message) else None
        reply = assistant.chat(user_id, message.text.strip(), metadata)

        if reply.image_url:
            if not send_dog_photo(message.chat.id, reply.image_url):
                logger.warning("photo not delivered | user=%s | url=%s", user_id, reply.image_url)

        if not reply_text_safe(bot, message, reply.text):
            logger.error("text reply not delivered | user=%s", user_id)

        logger.info("reply sent | user=%s", user_id)
    except Exception:
        logger.exception("handle_text failed | user=%s", user_id)
        reply_text_safe(
            bot,
            message,
            "Не удалось обработать сообщение (таймаут сети или ошибка сервиса). Попробуйте ещё раз.",
        )


def main() -> None:
    load_dotenv(override=True)
    proxy_url = resolve_proxy_url() or os.getenv("TELEGRAM_PROXY_URL", "").strip() or None
    start_tor_if_needed(proxy_url)
    try:
        proxy = prepare_telegram_bot(bot)
        me = bot.get_me()
    except Exception as exc:
        logger.error("Не удалось подключиться к Telegram API: %s", exc)
        print(
            "Не удалось подключиться к Telegram API.\n"
            "Быстрый старт:\n"
            "  D:\\Tor\\start-tor.ps1 или .\\scripts\\start-tor.ps1\n"
            "  TELEGRAM_AUTO_START_TOR=true и python bot.py\n"
            "  TELEGRAM_PROXY_URL=socks5h://127.0.0.1:9050\n"
            f"\nОшибка: {exc}",
            file=sys.stderr,
        )
        sys.exit(1)

    logger.info(
        "Haystack-бот запущен: @%s (proxy=%s, threshold=%s)",
        me.username,
        proxy or "прямое подключение",
        assistant.get_similarity_threshold(),
    )

    poll_timeout = int(os.getenv("TELEGRAM_POLL_TIMEOUT", "20"))
    poll_long = int(os.getenv("TELEGRAM_POLL_LONG_TIMEOUT", "20"))
    poll_restart_delay = int(os.getenv("TELEGRAM_POLL_RESTART_DELAY", "5"))

    while True:
        try:
            bot.infinity_polling(
                timeout=poll_timeout,
                long_polling_timeout=poll_long,
                allowed_updates=POLLING_ALLOWED_UPDATES,
                logger_level=logging.WARNING,
                skip_pending=True,
            )
            logger.warning("polling завершился без ошибки, перезапуск через %ss", poll_restart_delay)
        except KeyboardInterrupt:
            logger.info("Остановка бота")
            break
        except Exception as exc:
            delay = poll_restart_delay
            if "409" in str(exc) or "Conflict" in str(exc):
                delay = int(os.getenv("TELEGRAM_CONFLICT_RESTART_DELAY", "15"))
                logger.error(
                    "409 Conflict — запущено несколько экземпляров бота. "
                    "Остановите лишние и оставьте один. Повтор через %ss",
                    delay,
                )
            else:
                logger.error("polling упал: %s — перезапуск через %ss", exc, delay)
            time.sleep(delay)
            continue
        time.sleep(poll_restart_delay)


if __name__ == "__main__":
    main()
