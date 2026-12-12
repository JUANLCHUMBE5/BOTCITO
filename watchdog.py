from __future__ import annotations

import ctypes
import json
import logging
import os
import subprocess
import sys
import time
from pathlib import Path

import requests


ROOT = Path(__file__).resolve().parent
CHECK_INTERVAL_SECONDS = 60


def send_telegram(message: str) -> None:
    token = os.getenv("TELEGRAM_BOT_TOKEN") or os.getenv("TELEGRAM_TOKEN")
    chat_id = os.getenv("TELEGRAM_CHAT_ID") or os.getenv("CHAT_ID")
    if not token or not chat_id:
        return

    try:
        requests.post(
            f"https://api.telegram.org/bot{token}/sendMessage",
            json={
                "chat_id": chat_id,
                "text": message,
                "parse_mode": "Markdown",
                "disable_web_page_preview": True,
            },
            timeout=10,
        ).raise_for_status()
    except requests.RequestException as exc:
        logging.warning("No pude enviar alerta del watchdog: %s", exc)


MAX_BACKOFF_SECONDS = 900
MUTEX = r"Local\XRPTradingBot_SingleInstance"


def mutex_exists() -> bool:
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.OpenMutexW.restype = ctypes.c_void_p
    handle = kernel.OpenMutexW(0x00100000, False, MUTEX)  # SYNCHRONIZE
    if not handle:
        error = ctypes.get_last_error()
        if error == 2:  # ERROR_FILE_NOT_FOUND
            return False
        raise ctypes.WinError(error)  # Acceso denegado no implica ausencia.
    kernel.CloseHandle(ctypes.c_void_p(handle))
    return True


def health_url() -> str | None:
    web = json.loads((ROOT / "config/settings.json").read_text(encoding="utf-8-sig")).get("web", {})
    port = int(web.get("api_port", 8081))
    if not web.get("api_enabled", False) or port <= 0:
        return None
    host = web.get("host", "127.0.0.1")
    if host == "0.0.0.0":
        host = "127.0.0.1"
    elif host in ("::", "::1"):
        host = "[::1]"
    return f"http://{host}:{port}/health/live"


def live(url: str) -> bool:
    try:
        response = requests.get(url, timeout=3, allow_redirects=False)
        return response.status_code == 200 and response.json() == {"status": "ok"}
    except (requests.RequestException, ValueError):
        return False


def check_bot() -> bool:
    # Ejecutar en la misma sesión de Windows que main.py (mutex Local).
    # Si FastAPI está desactivada sólo se puede verificar el mutex.
    url = health_url()
    present = mutex_exists()
    healthy = live(url) if url else False
    if present or healthy:
        if present and (not url or healthy):
            return True
        # Una señal de vida basta para impedir un segundo proceso sobre MT5.
        send_telegram("⚠️ Estado inconsistente entre mutex y API. Revisar bot sin reinicio automático.")
        return False

    child = subprocess.Popen([sys.executable, "main.py"], cwd=ROOT)
    # main.py permanece activo. Cualquier salida temprana, incluso 0, es fallo.
    for _ in range(15):
        time.sleep(2)
        if child.poll() is not None:
            send_telegram(f"🚨 Falló el arranque del bot (código {child.returncode}).")
            return False
        if mutex_exists() and (not url or live(url)) and child.poll() is None:
            send_telegram("✅ Watchdog reinició el bot y verificó el arranque.")
            return True
    send_telegram("⚠️ No se pudo confirmar el arranque del bot.")
    return False


def main() -> None:
    if os.name != "nt":
        raise SystemExit("Este watchdog requiere Windows.")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(levelname)s | watchdog | %(message)s")
    send_telegram("🩺 Watchdog activo en Windows.")
    delay = CHECK_INTERVAL_SECONDS
    while True:
        try:
            ok = check_bot()
        except (OSError, ValueError) as exc:
            logging.exception("Error de supervisión")
            send_telegram(f"⚠️ Error de supervisión ({type(exc).__name__}).")
            ok = False
        # Tras fallos consecutivos esperar 60, 120, ... hasta 900 segundos.
        if ok:
            delay = CHECK_INTERVAL_SECONDS
        time.sleep(delay)
        if not ok:
            delay = min(2 * delay, MAX_BACKOFF_SECONDS)


if __name__ == "__main__":
    main()
