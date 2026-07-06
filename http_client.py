"""HTTP-клиент: внешние API — напрямую, прокси только по явной настройке."""

from __future__ import annotations

import os

import requests
from dotenv import load_dotenv

DEFAULT_USER_AGENT = "VPg06HaystackBot/1.0 (educational project)"


def normalize_proxy_url(proxy_url: str) -> str:
    if proxy_url.startswith("socks5://"):
        return "socks5h://" + proxy_url[len("socks5://") :]
    return proxy_url


def get_requests_proxies() -> dict[str, str] | None:
    """
    Прокси для внешних API (не Telegram).

    TELEGRAM_PROXY_URL намеренно не используется: random.dog и Wikimedia
  работают напрямую, а через Tor часто таймаутят.
    """
    load_dotenv(override=True)
    proxy_url = (
        os.getenv("EXTERNAL_API_PROXY", "").strip()
        or os.getenv("HTTP_PROXY", "").strip()
        or os.getenv("HTTPS_PROXY", "").strip()
    )
    if not proxy_url:
        return None
    proxy_url = normalize_proxy_url(proxy_url)
    return {"http": proxy_url, "https": proxy_url}


def http_get(
    url: str,
    *,
    timeout: float = 20,
    headers: dict[str, str] | None = None,
) -> requests.Response:
    merged_headers = {"User-Agent": DEFAULT_USER_AGENT}
    if headers:
        merged_headers.update(headers)
    return requests.get(
        url,
        timeout=timeout,
        proxies=get_requests_proxies(),
        headers=merged_headers,
    )
