"""Haystack Agent: персональный помощник с памятью в Pinecone."""

from __future__ import annotations

import logging
import os
from collections import defaultdict
from dataclasses import dataclass

from dotenv import load_dotenv
from haystack.components.agents import Agent
from haystack.components.generators.chat import OpenAIChatGenerator
from haystack.dataclasses import ChatMessage

from dog_tools import build_dog_tools, consume_pending_photo_url
from memory_store import HaystackPineconeMemory
from weather_tools import build_weather_tools

logger = logging.getLogger(__name__)

SYSTEM_PROMPT_TEMPLATE = """Ты умный персональный помощник в Telegram.

Твоя задача — вести непрерывный диалог, помнить контекст пользователя и отвечать как живой ассистент.
Используй долговременную память ниже (только сообщения пользователя из Pinecone), чтобы персонализировать ответы.
Если в памяти есть имя, город, предпочтения — обязательно учитывай их в ответе.

Инструменты (вызывай по запросу пользователя):
- cat_fact — случайный факт о кошках
- dog_fact — случайный факт о собаках
- dog_image_breed — фото собаки + описание породы через Vision; для конкретной породы передай breed_query
- dog_walk_weather — погода и совет для прогулки с собакой; передай city, если пользователь назвал город

Правила:
- На «факт о кошках» → cat_fact
- На «фото/порода собаки» → dog_image_breed
- На «погода для прогулки» → dog_walk_weather
- На вопросы о пользователе опирайся на память Pinecone

Отвечай на русском языке, дружелюбно и по делу.

Долговременная память пользователя (Pinecone, косинусный поиск):
{memory}
"""

MAX_HISTORY_MESSAGES = 20


@dataclass
class AssistantReply:
    text: str
    image_url: str | None = None


class PersonalAssistant:
    def __init__(self) -> None:
        load_dotenv(override=True)

        self.memory = HaystackPineconeMemory()
        self.chat_model = os.getenv("OPENAI_CHAT_MODEL", "gpt-4o-mini")
        self.memory_on_duplicate = os.getenv("MEMORY_ON_DUPLICATE", "update").strip().lower()
        self.openai_base_url = os.getenv("OPENAI_BASE_URL")

        generator_kwargs: dict[str, str] = {"model": self.chat_model}
        if self.openai_base_url:
            generator_kwargs["api_base_url"] = self.openai_base_url

        self.agent = Agent(
            chat_generator=OpenAIChatGenerator(**generator_kwargs),
            tools=build_dog_tools() + build_weather_tools(),
            exit_conditions=["text"],
            max_agent_steps=12,
            raise_on_tool_invocation_failure=False,
        )
        self.agent.warm_up()

        self._histories: dict[str, list[ChatMessage]] = defaultdict(list)

    @staticmethod
    def user_namespace(user_id: int) -> str:
        return f"user_{user_id}"

    def _get_memory_context(self, user_id: int, query: str) -> str:
        namespace = self.user_namespace(user_id)
        documents = self.memory.recall(namespace, query)
        return self.memory.format_context(documents, user_only=True)

    def _trim_history(self, history: list[ChatMessage]) -> list[ChatMessage]:
        if len(history) <= MAX_HISTORY_MESSAGES:
            return history
        return history[-MAX_HISTORY_MESSAGES:]

    def chat(
        self,
        user_id: int,
        user_message: str,
        user_metadata: dict | None = None,
    ) -> AssistantReply:
        namespace = self.user_namespace(user_id)
        memory_context = self._get_memory_context(user_id, user_message)

        system_message = ChatMessage.from_system(
            SYSTEM_PROMPT_TEMPLATE.format(memory=memory_context)
        )
        history = self._histories[namespace]
        messages = [system_message, *history, ChatMessage.from_user(user_message)]

        result = self.agent.run(messages=messages)
        reply_messages = result.get("messages", [])
        if not reply_messages:
            return AssistantReply(text="Не удалось сформировать ответ.")

        assistant_text = reply_messages[-1].text or "Не удалось сформировать ответ."
        image_url = consume_pending_photo_url()

        # В Pinecone сохраняем ТОЛЬКО сообщения пользователя (требование ДЗ)
        if user_metadata is not None:
            on_duplicate = "skip" if self.memory_on_duplicate == "skip" else "update"
            meta = dict(user_metadata)
            meta["role"] = "user"
            self.memory.remember(user_message, namespace, meta, on_duplicate=on_duplicate)

        history.append(ChatMessage.from_user(user_message))
        history.append(ChatMessage.from_assistant(assistant_text))
        self._histories[namespace] = self._trim_history(history)

        return AssistantReply(text=assistant_text, image_url=image_url)

    def show_memory(self, user_id: int) -> str:
        namespace = self.user_namespace(user_id)
        documents = self.memory.recall(
            namespace,
            "вся сохранённая информация о пользователе предпочтения факты",
            top_k=10,
        )
        return self.memory.format_context(documents, user_only=True)

    def forget(self, user_id: int) -> None:
        namespace = self.user_namespace(user_id)
        self.memory.forget(namespace)
        self._histories.pop(namespace, None)

    def get_similarity_threshold(self) -> float:
        return self.memory.get_similarity_threshold()
