"""Поиск фото пород собак через Wikimedia Commons."""

from __future__ import annotations

import logging
import random
import re
import urllib.parse

from http_client import http_get

logger = logging.getLogger(__name__)

WIKIMEDIA_API = "https://commons.wikimedia.org/w/api.php"

# Русские/английские синонимы → поисковые запросы Wikimedia
BREED_SEARCH_TERMS: dict[str, list[str]] = {
    "setter": ["English Setter dog", "Irish Setter dog", "Gordon Setter dog"],
    "сеттер": ["English Setter dog", "Irish Setter dog", "Gordon Setter dog"],
    "spaniel": ["English Springer Spaniel dog", "Cocker Spaniel dog"],
    "спаниель": ["English Springer Spaniel dog", "Cocker Spaniel dog"],
    "pointer": ["German Shorthaired Pointer dog", "English Pointer dog"],
    "поинтер": ["German Shorthaired Pointer dog", "English Pointer dog"],
    "retriever": ["Golden Retriever dog", "Labrador Retriever dog"],
    "ретривер": ["Golden Retriever dog", "Labrador Retriever dog"],
    "лабрадор": ["Labrador Retriever dog"],
    "labrador": ["Labrador Retriever dog"],
    "vizsla": ["Vizsla dog breed"],
    "визла": ["Vizsla dog breed"],
    "weimaraner": ["Weimaraner dog"],
    "веймаранер": ["Weimaraner dog"],
    "brittany": ["Brittany Spaniel dog"],
    "бретон": ["Brittany Spaniel dog"],
    "husky": ["Siberian Husky dog"],
    "хаски": ["Siberian Husky dog"],
    "collie": ["Border Collie dog"],
    "колли": ["Border Collie dog"],
    "shepherd": ["German Shepherd dog"],
    "овчарка": ["German Shepherd dog"],
    "dachshund": ["Dachshund dog"],
    "такса": ["Dachshund dog"],
    "poodle": ["Poodle dog"],
    "пудель": ["Poodle dog"],
    "beagle": ["Beagle dog"],
    "бигль": ["Beagle dog"],
}

BIRD_HUNTING_SEARCHES = [
    "English Setter hunting dog",
    "Springer Spaniel hunting dog",
    "German Shorthaired Pointer dog",
    "Brittany Spaniel dog",
    "Cocker Spaniel hunting dog",
    "Weimaraner hunting dog",
]

BIRD_HUNTING_KEYWORDS = (
    "пернат",
    "дичь",
    "утк",
    "утка",
    "bird",
    "game",
    "охотнич",
    "охотник",
    "охотничь",
    "птиц",
)


def _normalize_query(query: str) -> str:
    return re.sub(r"\s+", " ", query.strip().lower())


def resolve_search_terms(breed_query: str) -> list[str]:
    """Преобразует запрос пользователя в список поисковых фраз."""
    normalized = _normalize_query(breed_query)
    if not normalized:
        return []

    if any(keyword in normalized for keyword in BIRD_HUNTING_KEYWORDS):
        return list(BIRD_HUNTING_SEARCHES)

    for alias, terms in BREED_SEARCH_TERMS.items():
        if alias in normalized:
            return list(terms)

    # Общий fallback: ищем как породу по последнему значимому слову
    words = [w for w in re.split(r"[^\wа-яё]+", normalized, flags=re.IGNORECASE) if len(w) > 2]
    if words:
        candidate = words[-1]
        if candidate in BREED_SEARCH_TERMS:
            return list(BREED_SEARCH_TERMS[candidate])
        return [f"{candidate} dog breed", f"{candidate} dog"]

    return [f"{breed_query} dog breed"]


def search_wikimedia_image(search_term: str) -> str | None:
    params = urllib.parse.urlencode(
        {
            "action": "query",
            "generator": "search",
            "gsrsearch": search_term,
            "gsrnamespace": "6",
            "prop": "imageinfo",
            "iiprop": "url",
            "iiurlwidth": "960",
            "format": "json",
        }
    )
    response = http_get(f"{WIKIMEDIA_API}?{params}", timeout=20)
    response.raise_for_status()
    pages = response.json().get("query", {}).get("pages", {})
    for page in pages.values():
        imageinfo = page.get("imageinfo") or []
        if not imageinfo:
            continue
        url = imageinfo[0].get("thumburl") or imageinfo[0].get("url")
        if url and any(url.lower().endswith(ext) for ext in (".jpg", ".jpeg", ".png", ".webp")):
            return url
    return None


def fetch_breed_image_url(breed_query: str) -> tuple[str, str]:
    """
    Ищет фото породы. Возвращает (url, использованный_поисковый_запрос).
    """
    terms = resolve_search_terms(breed_query)
    random.shuffle(terms)
    for term in terms:
        try:
            url = search_wikimedia_image(term)
            if url:
                logger.info("breed image found | query=%r | search=%r | url=%s", breed_query, term, url)
                return url, term
        except Exception as exc:
            logger.warning("wikimedia search failed | term=%r | %s", term, exc)

    raise RuntimeError(
        f"Не удалось найти фото для запроса «{breed_query}». "
        "Попробуйте указать породу точнее, например: сеттер, спаниель, лабрадор."
    )
