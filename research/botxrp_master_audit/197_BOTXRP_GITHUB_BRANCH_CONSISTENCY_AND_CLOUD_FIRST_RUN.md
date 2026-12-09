# 197 — BOTXRP GitHub Branch Consistency & Cloud First Run

- **Fecha:** 2026-12-05 17:21 -05:00

## 1. Análisis de Ramas GitHub (`main` vs `develop`)
- **`main` (`2d705dc`):** `chore(main): stable V3.1A/B baseline without frozen V3.1C/D`.
- **`develop` (`d178b75`):** `feat(v3.1): clean experimental baseline (develop) with Linux compatibility`.
- **Por qué `develop` aparece 1 commit por detrás de `main`:** `main` se creó desde `develop` con 1 commit que elimina los 3 archivos congelados de `V3.1C/D` (`1,581` líneas):
  - `backend/services/multi_account_mt5.py` (-136)
  - `backend/v3/tx_state_store.py` (-1,009)
  - `backend/v3/virtual_accounts.py` (-436)
- **Protección recomendada para `main`:** Activar *Branch Protection Rule* en GitHub (`Require a pull request before merging`, `Do not allow bypassing`, bloquear `force push` y borrado de rama). No fusionar ramas automáticamente.

## 2. Configuración Definitiva Codex Cloud (sobre `develop`)
- **Setup Script Linux:**
  ```bash
  pip install -r requirements-dev.txt
  python -m compileall -q backend tests scripts main.py
  python -m pytest -q tests
  ```
- **Compatibilidad:** `requirements.txt` incluye `MetaTrader5>=5.0.45; sys_platform == "win32"`. Las pruebas corren sin MT5 (`367 passed, 6 skipped`).
- **Benchmark reproducible:** Comparar tiempo de `pip install -r requirements-dev.txt` + `python -m pytest -q tests` en Codex Cloud vs PC local (`64.94s` en operativo / `367 passed, 6 skipped` en copia limpia).

## 3. Monitoreo `BTCUSDTm` (17:04:16 – 17:20:54, ~16 min)
- **Líneas post-reinicio:** `2,195` totales | **`311` ciclos/registros `BTCUSDTm`** | **`0` errores**.
- **Latencias `BTCUSDTm`:** `P50 = 14.77 ms`, `P95 = 113.25 ms`.
- **Último ciclo:** `2026-12-05 17:20:54,271 | symbol=BTCUSDTm | signals=1 | cycles=2181 | p7=HOLD | orders_v3=0 | latency_ms=16.66`.
- **MT5 (`480694529`):** `0` posiciones abiertas, `0` órdenes pendientes, `real_trading=DISABLED`.
