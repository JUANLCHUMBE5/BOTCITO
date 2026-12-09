# 84 — Reporte de Hotfix Urgente P0 EURJPY (`execution.py`)

**Fecha:** 2026-12-04 (America/Lima)  
**Repositorio operativo:** `c:\Users\leonc\OneDrive\Documentos\Playground\xrp-trading-bot`  
**Respaldo previo:** `backups/hotfix_eurjpy_20261204/execution.py`  
**Instancia Demo activa:** `task-3754` (inicio `08:32:41` Lima, `6/6` workers, `RAG: 577`, Dashboard `:8082`)

---

## 1. Causa Raíz Detectada

En `backend/execution/execution.py`, `OrderExecutor.execute_entry` llamaba a `calculate_potential_loss(...)` en **4 puntos**:
1. **Línea 207** (`loss_per_lot`): pasaba `tick_value` y `tick_size` de `spec`, pero sin respaldo `jpy_usd_rate`.
2. **Línea 369** (`potential_loss` vs `risk_budget`): **omitía** `tick_value`, `tick_size` y `jpy_usd_rate`, lo que disparó `ValueError` en `EURJPYm` (`task-3473`, `01:06:49` Lima) y pausó nuevas entradas tras 3 ciclos fallidos.
3. **Línea 423** (`plan["risk_usd"]`): **omitía** `tick_value`, `tick_size` y `jpy_usd_rate`.
4. **Línea 552** (`entry_context["risk_usd"]`): **omitía** `tick_value`, `tick_size` y `jpy_usd_rate`.

**Auditoría de llamadas equivalentes en `backend/`:**
- `backend/services/trader.py:724`: ya pasaba `tick_value`, `tick_size` y `jpy_usd_rate`.
- `backend/controllers/dashboard_queries.py:111`, `backend/services/trader.py:657, 1924`, `backend/services/trader_reporting.py:69` y `backend/risk/risk.py:221`: llaman a `calculate_position_metrics`, que tiene fallback seguro a `current_price` sin lanzar excepción.

---

## 2. Solución Implementada (Exclusivamente Hotfix P0)

En `backend/execution/execution.py`:
- Extracción segura una sola vez tras `spec = self.client.get_symbol_spec(self.symbol) or {}`:
  - Validación de tipos numéricos (`isinstance(..., (int, float)) and not isinstance(..., bool)`) para `tick_value`, `tick_size` y `raw_jpy` (`USDJPYm` via `get_last_price`).
  - Paso unificado de `tick_value=tick_value, tick_size=tick_size, jpy_usd_rate=jpy_usd_rate` a las **4 llamadas** a `calculate_potential_loss` dentro de `execute_entry`.
- Prueba de regresión añadida en `tests/test_p0_isolated.py`: `test_p0_eurjpy_execute_entry_uses_tick_and_jpy_rate` (verifica `EURJPYm` con `tick_value=0, tick_size=0` y respaldo `USDJPYm=155.0`).
- Sincronizado también en `xrp-trading-bot-exp`.

---

## 3. Validación Cruzada y Verificación en Vivo

- **`pytest` completo en `xrp-trading-bot`:** **`230 passed, 1 warning in 80.74s`** (`0` fallos, `0` pruebas excluidas).
- **Codex CLI (`codex exec --sandbox read-only`, `task-3746`):** veredicto **APROBADO** sobre el diff completo `backups/hotfix_eurjpy_20261204/execution.py` vs `backend/execution/execution.py`.
- **Reinicio controlado en Demo (`task-3754`):**
  - Previo al arranque: `MT5 Balance $301.04 | Equity $301.04 | Open 0` (sin posiciones abiertas que proteger).
  - Arranque limpio a las `08:32:41` Lima: `6/6` workers activos (`EURUSDm`, `EURJPYm`, `XAUUSDm`, `USTECm`, `US30m`, `US500m`), `EURJPYm` analizando sin `ValueError` ni pausas de ciclo.
