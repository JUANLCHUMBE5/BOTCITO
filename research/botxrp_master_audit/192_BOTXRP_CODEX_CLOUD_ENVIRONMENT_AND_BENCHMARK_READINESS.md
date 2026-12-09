# 192 — BOTXRP Codex Cloud Environment & Benchmark Readiness

## 1. Compatibilidad Windows / Linux
- **Bloqueador resuelto en `botxrp-github-clean/requirements.txt`:** `MetaTrader5>=5.0.45; sys_platform == "win32"` permite `pip install` en Linux (Codex Cloud) sin romper Windows.
- **Código Python:** `exchange_client.py` y `mt5_notion_sync.py` encapsulan `MetaTrader5`; `main.py` y `web_server.py` protegen llamadas Win32 (`ctypes.windll`, `SO_EXCLUSIVEADDRUSE`).
- **Específico de Windows:** Ejecución real/demo contra `terminal64.exe`, `bot_watchdog.ps1`, `multi_account_mt5.py`.

## 2. Arquitectura Híbrida y Entornos Codex Cloud
- **GitHub Privado (`BOTXRP.git`):** Código limpio, PRs, `AGENTS.md`, `tests/`.
- **Codex Cloud (Linux):** Desarrollo, PRs, auditorías focalizadas, `pytest` (`BOTXRP-STABLE` / `BOTXRP-EXPERIMENTAL`). Internet activo solo en setup; secretos eliminados antes de la fase del agente.
- **PC Local Windows (actual):** MT5, BOTXRP Demo (`PID 25888`), PostgreSQL (`5433`), Dashboard (`8082`).

## 3. Línea Base de Benchmark (Informe 186)
- **PC Local:** Windows 11 (`8C/16T`, `29.87 GB` RAM), `CPU_AVG=11.30%`, `RAM_AVG=18.38 GB`, BOTXRP `233.1 MB`, MT5 `123.3 MB`, `pytest` en copia limpia `367 passed, 6 skipped`.
- **Codex Cloud / VPS Windows:** Pendiente de medición una vez conectado GitHub.
