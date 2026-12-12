# Validación QA — Fixes P0 (Codex) y Experimento Shadow `manual_bias_strict` (Antigravity)

- **Veredicto:** **PASS**
- **Fecha:** 2026-12-12
- **Repositorio:** `C:\Users\leonc\OneDrive\Documentos\Playground\xrp-trading-bot`
- **Commit base (HEAD):** `dc94fbb` (`main...origin/main`, sin commits nuevos)

---

## 1. Revisión de `git status`, `git diff` e invariantes de protección

- **Sin commits nuevos:** `HEAD` permanece en `dc94fbb` (2026-12-09). Ninguno de los workers creó commits.
- **Alcance exacto de la tanda (13 archivos modificados/creados entre `13:29:33` y `13:34:16`):**
  - **Codex (A — 7 archivos):**
    - `backend/services/trader_positions.py`
    - `backend/services/position_evaluator.py`
    - `backend/storage/models.py`
    - `main.py`
    - `watchdog.py`
    - `scripts/train_ml_model.py`
    - `tests/test_p0_backend.py`
  - **Antigravity (B — 6 archivos):**
    - `backend/signals/manual_bias_strict.py`
    - `backend/services/manual_bias_strict_shadow.py`
    - `backend/config/config_models.py`
    - `backend/config/config.py`
    - `backend/services/trader.py`
    - `tests/test_manual_bias_strict_shadow.py`
- **Parámetros de riesgo/sizing intactos por esta tanda:** ninguno de los 13 archivos modificó `capital_fraction`, `demo_capital_fraction`, risk budgets ni daily loss limits. `config/settings.json` no fue tocado por esta tanda (última modificación `12:44:41`, previa al inicio de los workers).
- **`trading_mode`:** permanece en `"demo"` en `config/settings.json`.
- **Estrategia live `zone_bos_retest`:** `strategy_mode` sigue en `"zone_bos_retest"` en `config/settings.json` y `backend/signals/zone_bos_retest.py` no fue tocado por esta tanda (última modificación `01:21:33`, previa a los workers).
- **Nota de higiene Git (cambios preexistentes a la tanda):** el working tree contiene 77 archivos modificados/eliminados y múltiples archivos untracked previos a las `13:25` (desde `dc94fbb`), incluyendo cambios anteriores en `config/settings.json` (`12:44:41`) y `backend/signals/zone_bos_retest.py` (`01:21:33`). Ninguno corresponde a esta tanda, pero se recomienda no ejecutar `git add -A` sin revisar y separar commits previamente.

---

## 2. Validación de fixes P0 (Codex) — **PASS**

1. **`entry_order_id` en trazas + MFE/MAE (`backend/services/trader_positions.py:121-150`, `backend/services/position_evaluator.py:97`, `backend/storage/models.py:39`):**
   - Usa `position.entry_order_id` para consultar y cerrar la traza en `ProspectiveTraceStore`.
   - Descuenta salidas parciales (`OUT` / `OUT_BY`) de `(trace.entry_fill_volume or trace.volume_lots)` al calcular `_cl_vol` cuando el callback final recibe `quantity=0`.
   - Registra `mfe_usd=getattr(position, "favorable_peak_pnl_usd", None)` y `mae_usd=getattr(position, "mae_usd", None)` (nuevo campo opcional `mae_usd: float | None = None` en `Position`, actualizado en `_apply_small_profit_protection` solo como telemetría sin alterar salidas).
   - Cierra `_trace_store` de forma segura en bloque `finally:`.
2. **Alerta REAL para Exness (`main.py:114`):**
   - Se eliminó la exclusión `and config.exchange != "exness"`. Ahora cuando `config.trading_mode == "real"`, se envía `notifier.send_security_alert(...)` para cada cuenta configurada.
3. **Watchdog compatible con Windows (`watchdog.py`):**
   - Valida `os.name == "nt"`.
   - Usa el mutex de Windows `Local\XRPTradingBot_SingleInstance` mediante `ctypes.WinDLL("kernel32", use_last_error=True)` y `OpenMutexW`, diferenciando `ERROR_FILE_NOT_FOUND` (2) de errores de acceso.
   - Verifica `/health/live` según `config/settings.json`, impide relanzar procesos duplicados si existe señal inconsistente entre mutex y API, valida el arranque durante `30s` (`15 * 2s`) y aplica backoff exponencial `60..900s` con reset a `60s`.
4. **`scripts/train_ml_model.py` deprecado:**
   - Reducido a un stub que lanza `SystemExit` indicando usar `scripts/train_entry_quality_model.py`, sin generar artefactos.
5. **Pruebas unitarias (`tests/test_p0_backend.py`):**
   - Cubre los 4 fixes (traza de cierre con MFE/MAE, alerta de arranque `real`/`exness`, watchdog sin duplicados + verificación HTTP + backoff, y trainer retirado).

---

## 3. Validación de experimento SHADOW `manual_bias_strict` (Antigravity) — **PASS**

- **Apagado por defecto:** `ManualBiasStrictShadowConfig.enabled = False` y `shadow_only = True` (`backend/config/config_models.py:305-317`, `backend/config/config.py:338-371`); `config/settings.json` no lo habilita.
- **Doble salvaguarda `shadow_only=True`:** validada tanto en `validate_config` (`backend/config/config.py:378-379`) como en `ManualBiasStrictShadowService.__init__` (`backend/services/manual_bias_strict_shadow.py:54-55`).
- **Cero órdenes y aislamiento total:**
  - `manual_bias_strict.py` y `manual_bias_strict_shadow.py` no importan ni invocan `OrderExecutor`, `ExchangeClient` ni MT5.
  - Siempre registra decisiones en `ProspectiveTraceStore` con `TraceMode.SHADOW`, `order_sent=False`, `volume_lots=0.0`, `risk_usd=0.0`, `execution_mode="SHADOW"`, y retorna `{"shadow_only": True, "order_sent": False, ...}`.
  - Integrado en `AccountTrader._run_once` (`backend/services/trader.py:456-471`) únicamente cuando `mb_cfg.enabled` es `True`, envuelto en `try/except`, sin alterar el flujo de ejecución live.
- **Lógica SMC estricta verificada (`backend/signals/manual_bias_strict.py` y `tests/test_manual_bias_strict_shadow.py`):**
  - Clasificación de ventanas en `America/New_York` con soporte DST (`LONDON_STRICT` 01:00–05:00, `NY_STRICT` 07:00–12:00 con preferencia 08:30–10:30, bloqueo >= 12:00 NY y fin de semana).
  - Detección causal de liquidity sweep (PDH/PDL o `SESSION_HIGH`/`SESSION_LOW`), Order Block, desplazamiento direccional, vigencia/no invalidación y retest.
  - Veto por noticias USD de alto impacto (`MacroCalendarService` y `NewsService`) y límite diario de 1 trade/día y 1 activo/día.

---

## 4. Ejecución de pruebas

- **Comando ejecutado:** `.venv\Scripts\python.exe -m pytest tests -x -q`
- **Resultado exacto:** `342 passed, 1 warning in 91.00s (0:01:31)` (código de salida `0`).
- **Warning único (preexistente de entorno Windows/loky):**
  - `tests/test_family_ml_and_utc_hours.py::test_train_entry_quality_model_by_family_generates_family_artifacts` (`UserWarning: Could not find the number of physical cores...`).

---

## 5. Observaciones menores no bloqueantes (P2 / seguimiento futuro)

1. **`backend/services/trader_positions.py:73-82` y `119-150`:** el bloque `ProspectiveTraceStore.record_close` se ejecuta después de los `return` tempranos cuando falta `entry_trade` o `feature_vector`; si una posición cerrara sin `feature_vector` en `entry_trade`, no se registraría el cierre en la traza prospectiva.
2. **`backend/services/position_evaluator.py:97`:** `mae_usd` se actualiza únicamente en `_apply_small_profit_protection`, por lo que las posiciones swing gestionadas por `_manage_swing_position` conservan `mae_usd=None` (seguro para `record_close`, pero sin telemetría MAE en swings).
3. **`backend/services/manual_bias_strict_shadow.py:60-62`:** `_seen_bars` crece en memoria sin poda y los contadores diarios (`_approved_trades_by_day` / `_approved_assets_by_day`) se reinician si el proceso se reinicia dentro del mismo día NY.
