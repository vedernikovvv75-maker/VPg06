"""Безопасные вызовы Telegram API с повторами (Tor часто таймаутит)."""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from typing import TypeVar

import requests
import telebot
from telebot import types

logger = logging.getLogger(__name__)

T = TypeVar("T")

DEFAULT_RETRIES = 3
DEFAULT_RETRY_DELAY = 2.0

NETWORK_ERRORS = (
    requests.exceptions.ReadTimeout,
    requests.exceptions.ConnectTimeout,
    requests.exceptions.ConnectionError,
    requests.exceptions.Timeout,
)


class ResilientTelegramExceptionHandler(telebot.ExceptionHandler):
    """Не даёт polling упасть из-за таймаутов Tor."""

    def handle(self, exception: Exception) -> bool:
        if isinstance(exception, NETWORK_ERRORS):
            logger.warning("Сетевой таймаут Telegram (polling продолжится): %s", exception)
            return True
        return False


def telegram_call(
    action: str,
    func: Callable[[], T],
    *,
    retries: int = DEFAULT_RETRIES,
    delay: float = DEFAULT_RETRY_DELAY,
) -> T | None:
    """Вызывает Telegram API с повторами; при неудаче возвращает None."""
    last_exc: Exception | None = None
    for attempt in range(1, retries + 1):
        try:
            return func()
        except Exception as exc:
            last_exc = exc
            logger.warning(
                "telegram %s failed | attempt=%s/%s | %s",
                action,
                attempt,
                retries,
                exc,
            )
            if attempt < retries:
                time.sleep(delay)
    logger.error("telegram %s gave up | %s", action, last_exc)
    return None


def send_chat_action_safe(bot: telebot.TeleBot, chat_id: int, action: str = "typing") -> None:
    telegram_call(
        "send_chat_action",
        lambda: bot.send_chat_action(chat_id, action),
        retries=2,
    )


def reply_text_safe(bot: telebot.TeleBot, message: types.Message, text: str) -> bool:
    result = telegram_call("reply_to", lambda: bot.reply_to(message, text))
    return result is not None


def send_photo_bytes_safe(
    bot: telebot.TeleBot,
    chat_id: int,
    photo_bytes,
    *,
    caption: str | None = None,
) -> bool:
    def _send() -> object:
        if caption:
            return bot.send_photo(chat_id, photo_bytes, caption=caption[:1024])
        return bot.send_photo(chat_id, photo_bytes)

    result = telegram_call("send_photo", _send, retries=3, delay=3.0)
    return result is not None
