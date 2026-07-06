"""Погода и рекомендации для прогулок с собакой."""

from __future__ import annotations

import logging
import os
import re
import urllib.parse

from dotenv import load_dotenv
from haystack.tools import Tool

from http_client import http_get

logger = logging.getLogger(__name__)

OPEN_METEO_GEO_URL = "https://geocoding-api.open-meteo.com/v1/search"
OPEN_METEO_FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
OPENWEATHER_URL = "https://api.openweathermap.org/data/2.5/weather"

WMO_WEATHER: dict[int, str] = {
    0: "ясно",
    1: "преимущественно ясно",
    2: "переменная облачность",
    3: "пасмурно",
    45: "туман",
    48: "изморозь",
    51: "морось",
    53: "морось",
    55: "сильная морось",
    61: "дождь",
    63: "дождь",
    65: "ливень",
    71: "снег",
    73: "снег",
    75: "сильный снег",
    80: "ливень",
    81: "ливень",
    82: "сильный ливень",
    95: "гроза",
    96: "гроза с градом",
    99: "сильная гроза с градом",
}


def _default_city() -> str:
    load_dotenv(override=True)
    return os.getenv("WEATHER_DEFAULT_CITY", "Moscow").strip() or "Moscow"


def _geocode_city(city: str) -> tuple[float, float, str]:
    response = http_get(
        f"{OPEN_METEO_GEO_URL}?{urllib.parse.urlencode({'name': city, 'count': 1, 'language': 'ru'})}",
        timeout=15,
    )
    response.raise_for_status()
    results = response.json().get("results") or []
    if not results:
        raise ValueError(f"Город «{city}» не найден.")
    place = results[0]
    name = place.get("name", city)
    admin = place.get("admin1") or place.get("country") or ""
    label = f"{name}, {admin}".strip(", ")
    return float(place["latitude"]), float(place["longitude"]), label


def _fetch_open_meteo(lat: float, lon: float) -> dict:
    params = urllib.parse.urlencode(
        {
            "latitude": lat,
            "longitude": lon,
            "current": (
                "temperature_2m,apparent_temperature,relative_humidity_2m,"
                "precipitation,weather_code,wind_speed_10m"
            ),
            "timezone": "auto",
        }
    )
    response = http_get(f"{OPEN_METEO_FORECAST_URL}?{params}", timeout=12)
    response.raise_for_status()
    return response.json()["current"]


def _fetch_openweather(city: str) -> dict:
    api_key = os.getenv("OPENWEATHER_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("OPENWEATHER_API_KEY не задан")

    params = urllib.parse.urlencode(
        {"q": city, "appid": api_key, "units": "metric", "lang": "ru"}
    )
    response = http_get(f"{OPENWEATHER_URL}?{params}", timeout=15)
    response.raise_for_status()
    data = response.json()
    wind = data.get("wind", {})
    weather = (data.get("weather") or [{}])[0]
    rain = data.get("rain", {}).get("1h", 0) or 0
    snow = data.get("snow", {}).get("1h", 0) or 0
    return {
        "place": data.get("name", city),
        "temp_c": data["main"]["temp"],
        "feels_like_c": data["main"].get("feels_like"),
        "humidity": data["main"].get("humidity"),
        "precip_mm": rain + snow,
        "wind_ms": wind.get("speed", 0),
        "weather": weather.get("description", "неизвестно"),
    }


def _fetch_wttr_line(city: str) -> str:
    encoded = urllib.parse.quote(city)
    response = http_get(
        f"https://wttr.in/{encoded}?format=3&lang=ru",
        timeout=20,
        headers={"User-Agent": "curl/8.0"},
    )
    response.raise_for_status()
    return response.text.strip()


def _parse_temp_from_line(line: str) -> float | None:
    match = re.search(r"([+-]?\d+)\s*°?C", line, re.IGNORECASE)
    if match:
        return float(match.group(1))
    return None


def _walk_advice(
    *,
    temp_c: float | None,
    feels_like_c: float | None,
    precip_mm: float | None,
    wind_ms: float | None,
    weather: str,
) -> tuple[str, list[str]]:
    tips: list[str] = []
    effective = feels_like_c if feels_like_c is not None else temp_c
    weather_lower = weather.lower()

    if effective is None:
        return "неизвестно", ["Не удалось точно оценить условия — смотрите на небо и поведение собаки."]

    if effective >= 28:
        tips.append("Жарко: гуляйте рано утром или поздним вечером, возьмите воду.")
    elif effective <= -15:
        tips.append("Мороз: укоротите прогулку, защитите лапы (бальзам/ботинки).")
    elif effective <= -5:
        tips.append("Холодно: для короткошёрстных пород — свитер или попону.")

    if precip_mm and precip_mm > 0:
        tips.append("Осадки: дождевик для собаки или более короткая прогулка.")
    elif any(word in weather_lower for word in ("дожд", "ливень", "морос", "rain", "drizzle")):
        tips.append("Дождь: возьмите дождевик или прогуляйтесь под козырьками.")
    elif any(word in weather_lower for word in ("снег", "snow")):
        tips.append("Снег: следите за комками снега между пальцами лап.")

    if wind_ms and wind_ms >= 10:
        tips.append("Сильный ветер: избегайте открытых набережных и площадей.")

    if any(word in weather_lower for word in ("гроз", "thunder", "storm")):
        tips.append("Гроза: лучше отложить прогулку до улучшения погоды.")
        return "не рекомендуется", tips

    if effective >= 30 or effective <= -20:
        return "не рекомендуется", tips
    if tips:
        return "осторожно", tips
    return "отлично", ["Отличная погода для прогулки с собакой!"]


def _format_weather_report(
    place: str,
    temp_c: float | None,
    feels_like_c: float | None,
    humidity: int | None,
    precip_mm: float | None,
    wind_ms: float | None,
    weather: str,
    source: str,
) -> str:
    verdict, tips = _walk_advice(
        temp_c=temp_c,
        feels_like_c=feels_like_c,
        precip_mm=precip_mm,
        wind_ms=wind_ms,
        weather=weather,
    )

    lines = [
        f"Погода для прогулки с собакой — {place}",
        f"Источник: {source}",
        f"Сейчас: {weather}",
    ]
    if temp_c is not None:
        lines.append(f"Температура: {temp_c:.0f}°C")
    if feels_like_c is not None:
        lines.append(f"Ощущается как: {feels_like_c:.0f}°C")
    if humidity is not None:
        lines.append(f"Влажность: {humidity}%")
    if precip_mm is not None:
        lines.append(f"Осадки (сейчас): {precip_mm:.1f} мм")
    if wind_ms is not None:
        lines.append(f"Ветер: {wind_ms:.1f} м/с")

    lines.append(f"\nВердикт для прогулки: {verdict.upper()}")
    lines.extend(f"• {tip}" for tip in tips)
    return "\n".join(lines)


def get_dog_walk_weather(city: str = "") -> str:
    """Возвращает погоду и советы для прогулки с собакой."""
    load_dotenv(override=True)
    city = (city or _default_city()).strip()

    # 1) Open-Meteo (бесплатно, без ключа)
    try:
        lat, lon, place = _geocode_city(city)
        current = _fetch_open_meteo(lat, lon)
        weather_code = int(current.get("weather_code", -1))
        weather = WMO_WEATHER.get(weather_code, "переменная погода")
        return _format_weather_report(
            place=place,
            temp_c=float(current["temperature_2m"]),
            feels_like_c=float(current.get("apparent_temperature", current["temperature_2m"])),
            humidity=int(current.get("relative_humidity_2m", 0)),
            precip_mm=float(current.get("precipitation", 0)),
            wind_ms=float(current.get("wind_speed_10m", 0)),
            weather=weather,
            source="Open-Meteo",
        )
    except Exception as exc:
        logger.warning("Open-Meteo недоступен для %r: %s", city, exc)

    # 2) OpenWeatherMap (если есть ключ)
    try:
        data = _fetch_openweather(city)
        return _format_weather_report(
            place=data["place"],
            temp_c=float(data["temp_c"]),
            feels_like_c=float(data.get("feels_like_c") or data["temp_c"]),
            humidity=int(data.get("humidity") or 0),
            precip_mm=float(data.get("precip_mm") or 0),
            wind_ms=float(data.get("wind_ms") or 0),
            weather=str(data.get("weather", "неизвестно")),
            source="OpenWeatherMap",
        )
    except Exception as exc:
        logger.warning("OpenWeatherMap недоступен для %r: %s", city, exc)

    # 3) wttr.in — короткий формат
    try:
        line = _fetch_wttr_line(city)
        temp = _parse_temp_from_line(line)
        verdict, tips = _walk_advice(
            temp_c=temp,
            feels_like_c=temp,
            precip_mm=None,
            wind_ms=None,
            weather=line,
        )
        report = [
            f"Погода для прогулки с собакой — {city}",
            "Источник: wttr.in",
            line,
            f"\nВердикт для прогулки: {verdict.upper()}",
        ]
        report.extend(f"• {tip}" for tip in tips)
        return "\n".join(report)
    except Exception as exc:
        logger.error("Все источники погоды недоступны для %r: %s", city, exc)
        return (
            f"Не удалось получить погоду для «{city}». "
            "Попробуйте указать город латиницей (Moscow) или задайте OPENWEATHER_API_KEY в .env."
        )


def build_weather_tools() -> list[Tool]:
    return [
        Tool(
            name="dog_walk_weather",
            description=(
                "Получить текущую погоду и рекомендацию, подходит ли сейчас гулять с собакой. "
                "Передай city на русском или английском (Москва, Moscow, Санкт-Петербург). "
                "Если город не указан — используется WEATHER_DEFAULT_CITY из настроек."
            ),
            parameters={
                "type": "object",
                "properties": {
                    "city": {
                        "type": "string",
                        "description": "Город для прогноза, например: Москва, Novosibirsk",
                    }
                },
                "required": [],
            },
            function=get_dog_walk_weather,
        ),
    ]
