"""Автозапуск Tor Expert Bundle перед стартом Telegram-бота (Windows, без Docker)."""

from __future__ import annotations

import logging
import os
import socket
import subprocess
import time
from pathlib import Path
from urllib.parse import urlparse

import requests
from dotenv import load_dotenv

load_dotenv()

logger = logging.getLogger(__name__)

TELEGRAM_PROBE_URL = "https://api.telegram.org/"


def _env_truthy(name: str, default: bool = False) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in ("1", "true", "yes", "on")


def is_port_open(host: str, port: int, timeout: float = 1.0) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def _parse_proxy_host_port(proxy_url: str) -> tuple[str, int]:
    parsed = urlparse(proxy_url)
    if not parsed.hostname or not parsed.port:
        raise RuntimeError(
            f"TELEGRAM_PROXY_URL={proxy_url!r} — ожидается формат socks5h://127.0.0.1:9050"
        )
    return parsed.hostname, parsed.port


def _normalize_proxy_url(proxy_url: str) -> str:
    if proxy_url.startswith("socks5://"):
        return "socks5h://" + proxy_url[len("socks5://") :]
    return proxy_url


def _read_log_tail(log_path: Path, max_bytes: int = 65536) -> str:
    if not log_path.exists():
        return ""
    size = log_path.stat().st_size
    with log_path.open("rb") as handle:
        if size > max_bytes:
            handle.seek(size - max_bytes)
        return handle.read().decode("utf-8", errors="ignore")


def is_tor_bootstrapped(log_path: Path) -> bool:
    return "Bootstrapped 100%" in _read_log_tail(log_path)


def wait_for_tor(
    log_path: Path,
    host: str,
    port: int,
    timeout_seconds: int,
) -> None:
    """Ждёт строку Bootstrapped 100% в логе Tor."""
    deadline = time.monotonic() + timeout_seconds
    while time.monotonic() < deadline:
        if is_tor_bootstrapped(log_path):
            return
        if is_port_open(host, port) and is_tor_bootstrapped(log_path):
            return
        time.sleep(1)

    if is_port_open(host, port):
        raise RuntimeError(
            f"Tor открыл SOCKS-порт {host}:{port}, но не дошёл до Bootstrapped 100% "
            f"за {timeout_seconds} с. Проверьте {log_path}"
        )
    raise RuntimeError(
        f"Tor не запустился за {timeout_seconds} с: SOCKS-порт {host}:{port} не открылся. "
        f"Проверьте TOR_EXE_PATH и {log_path}"
    )


def wait_for_tor_circuit(proxy_url: str, timeout_seconds: int = 30) -> None:
    """Проверяет доступность Telegram API через SOCKS5 после bootstrap."""
    normalized = _normalize_proxy_url(proxy_url)
    proxies = {"http": normalized, "https": normalized}
    deadline = time.monotonic() + timeout_seconds
    while time.monotonic() < deadline:
        try:
            response = requests.get(
                TELEGRAM_PROBE_URL,
                proxies=proxies,
                timeout=8,
            )
            if response.status_code in (200, 302):
                logger.info("Telegram API доступен через Tor")
                return
        except Exception:
            pass
        time.sleep(2)
    raise RuntimeError(
        f"Tor bootstrap завершён, но Telegram API через {normalized} недоступен "
        f"за {timeout_seconds} с"
    )


def start_tor_if_needed(proxy_url: str | None) -> None:
    if not _env_truthy("TELEGRAM_AUTO_START_TOR", default=True):
        return

    if not proxy_url:
        raise RuntimeError(
            "TELEGRAM_AUTO_START_TOR=true, но TELEGRAM_PROXY_URL не задан.\n"
            "Добавьте в .env: TELEGRAM_PROXY_URL=socks5h://127.0.0.1:9050"
        )

    host, port = _parse_proxy_host_port(proxy_url)
    tor_exe_path = Path(os.getenv("TOR_EXE_PATH", r"D:\Tor\tor\tor.exe"))
    tor_config_path = Path(os.getenv("TOR_CONFIG_PATH", r"D:\Tor\data\torrc"))
    tor_log_path = Path(os.getenv("TOR_LOG_PATH", r"D:\Tor\data\tor-notices.log"))
    timeout_seconds = int(os.getenv("TOR_STARTUP_TIMEOUT", "180"))

    if is_port_open(host, port):
        if is_tor_bootstrapped(tor_log_path):
            logger.info("Tor уже готов: %s:%s", host, port)
            return
        logger.info(
            "SOCKS-порт %s:%s открыт, ожидаю Bootstrapped 100%% в %s",
            host,
            port,
            tor_log_path,
        )
        wait_for_tor(tor_log_path, host, port, timeout_seconds)
        wait_for_tor_circuit(proxy_url, timeout_seconds=min(30, timeout_seconds))
        logger.info("Tor готов: %s:%s", host, port)
        return

    if not tor_exe_path.exists():
        raise RuntimeError(
            f"Tor не найден: {tor_exe_path}\n"
            "Установите Tor Expert Bundle в D:\\Tor или укажите TOR_EXE_PATH в .env"
        )
    if not tor_config_path.exists():
        raise RuntimeError(
            f"Конфиг Tor не найден: {tor_config_path}\n"
            "Укажите TOR_CONFIG_PATH в .env"
        )

    logger.info("Запускаю Tor перед стартом бота...")
    subprocess.Popen(
        [str(tor_exe_path), "-f", str(tor_config_path)],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    wait_for_tor(tor_log_path, host, port, timeout_seconds)
    wait_for_tor_circuit(proxy_url, timeout_seconds=min(30, timeout_seconds))
    logger.info("Tor готов: %s:%s", host, port)
