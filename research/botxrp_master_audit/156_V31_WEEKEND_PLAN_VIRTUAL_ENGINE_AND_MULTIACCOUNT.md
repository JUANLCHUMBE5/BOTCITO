# 156 — BOTXRP V3.1: Plan Fin de Semana (4–6 Dic), Virtual Account Engine, Multi-Account MT5 y Weekend Intelligence

**Fecha:** 2026-12-04  
**Rama experimental:** `v3.0-unified` (`c:\Users\leonc\OneDrive\Documentos\Playground\xrp-trading-bot-exp`)  
**Bot Demo activo:** `task-4345` (intacto, `real_trading = DISABLED`)

---

## 1. Cronograma de Tres Fases (4–6 Dic -> Lunes 7 Dic)

| Fase | Alcance | Estado |
| :--- | :--- | :--- |
| **Viernes 4 Dic** | Regresión `0.04` vs `volume_min` (`144–146`), reconciliación semanal + forense (`151–152`), deduplicación persistente `v3_dedup_state.json`, `P7` monotónico, `SymbolAdaptiveSizingEngine` (`148`), `AdaptiveRiskRewardEngine` (`154`), `AdaptivePositionScalingEngine` (`155`) | **Completado en experimental** (`302 passed` previo) |
| **Sábado 5 Dic** | `VirtualAccountEngine` completo (`backend/v3/virtual_accounts.py`), `MultiAccountMT5Coordinator` (`backend/services/multi_account_mt5.py`), `WeekendIntelligenceMode` (`backend/v3/weekend_intelligence.py`) + backtesting extendido `×1..×4` | **Implementado y probado en experimental** (`3/3` unitarios; suite completa en curso) |
| **Domingo 6 Dic** | Auditoría integral con Codex CLI (pendiente de reinicio de cuota tras `6:56 PM`), backup completo, validación de rollback y propuesta de despliegue controlado Demo previo al **lunes 7 de diciembre** (`Demo_330` vs `Demo_100`) | **Pendiente Codex CLI + autorización humana** |

---

## 2. Nuevos Módulos Experimentales Implementados

1. **`VirtualAccountEngine` (`backend/v3/virtual_accounts.py`):**
   - Carteras simuladas independientes para `$50, $60, $90, $100, $150, $200, $300, $500, $1,000`.
   - Mantiene `balance_usd`, `equity_usd`, `margin_used_usd`, `free_margin_usd`, `open_positions`, `trade_history`, Bid/Ask, spread, comisión, slippage, `max_drawdown_pct` y persistencia atómica en `data/v3_virtual_accounts_state.json` (`orders_sent = 0`).
2. **`MultiAccountMT5Coordinator` (`backend/services/multi_account_mt5.py`):**
   - Aislamiento estricto por proceso y terminal portátil para `demo_current` (`$330.61`), `pilot_100` (`$100`) y `pilot_50` (`$50`), con prohibición explícita de `mt5.login()` dinámico (`CrossAccountIsolationError`), referencias únicamente a variables de entorno y publicador compartido read-only de `MarketSnapshot`.
3. **`WeekendIntelligenceMode` (`backend/v3/weekend_intelligence.py`):**
   - Detecta cierres de fin de semana (`Vie 22:00 UTC -> Dom 22:00 UTC`) y ejecuta análisis histórico offline sin órdenes (`orders_sent = 0`, `auto_promoted = False`).
