# VPg06 — Haystack Agent в Telegram с Pinecone-памятью

Telegram-помощник на **Haystack Agent** с долговременной памятью в **Pinecone**, инструментами для фактов о животных, фото пород собак (OpenAI Vision) и погоды для прогулки. Обход блокировки Bot API — через **Tor/SOCKS5**.

## Возможности

- **Haystack Agent** (`agent_service.py`) — диалог с LLM и вызов инструментов по запросу
- **Pinecone-память** (`memory_store.py`) — семантический поиск, дедупликация по косинусному сходству
- **Инструменты агента:**
  - `cat_fact` / `dog_fact` — случайные факты
  - `dog_image_breed` — фото + описание породы через Vision
  - `dog_walk_weather` — погода и совет для прогулки с собакой
- **Tor** — автозапуск нативного Tor Expert Bundle (`tor_launcher.py`) или ручной SOCKS5-прокси

## Быстрый старт

### 1. Окружение

```powershell
python -m venv venv
.\venv\Scripts\pip install -r requirements.txt
copy EnvExample .env
```

Заполните `.env`: токен бота, ключи Pinecone и ProxyAPI/OpenAI.

### 2. Tor (если Telegram API недоступен)

В `.env` укажите пути к Tor Expert Bundle или запустите Tor вручную:

```
TELEGRAM_PROXY_URL=socks5h://127.0.0.1:9050
TELEGRAM_AUTO_TOR=true
TELEGRAM_AUTO_START_TOR=true
```

### 3. Запуск бота

```powershell
.\venv\Scripts\python.exe bot.py
```

Или через скрипт:

```powershell
.\scripts\start-bot.ps1
```

## Команды бота

| Команда | Описание |
|---------|----------|
| `/start` | Приветствие и краткая справка |
| `/memory` | Показать сохранённые факты о пользователе |
| `/forget` | Очистить память пользователя |

Примеры запросов в чате: «факт о кошках», «покажи лабрадора», «погода для прогулки в Москве».

## Структура проекта

```
bot.py              — точка входа, Telegram polling
agent_service.py    — Haystack Agent + system prompt
memory_store.py     — Pinecone через haystack-integrations
dog_tools.py        — факты и фото собак (Vision)
weather_tools.py    — погода для прогулки (Open-Meteo)
telegram_proxy.py   — SOCKS5 / Tor для Bot API
tor_launcher.py     — автозапуск Tor на Windows
scripts/            — start-bot.ps1, start-tor.ps1
EnvExample          — шаблон .env
```

## Переменные окружения

| Переменная | Описание |
|------------|----------|
| `TELEGRAM_BOT_TOKEN` | Токен от @BotFather |
| `PINECONE_API_KEY` | Ключ Pinecone |
| `PINECONE_INDEX_NAME` | Имя индекса (dimension 512) |
| `OPENAI_API_KEY` | Ключ ProxyAPI / OpenAI |
| `OPENAI_BASE_URL` | `https://api.proxyapi.ru/openai/v1` |
| `OPENAI_CHAT_MODEL` | Модель для агента |
| `MEMORY_SIMILARITY_THRESHOLD` | Порог дедупликации памяти (`0.74`) |
| `TELEGRAM_PROXY_URL` | SOCKS5-прокси для Telegram |
| `WEATHER_DEFAULT_CITY` | Город по умолчанию для погоды |

Полный список — в [EnvExample](EnvExample).

## Лицензия

Учебный проект.
