# 122 — V3 Dynamic Position Sizing (`SymbolSpec` + P0 Lot Guards)

**Fecha:** 2026-12-04  
**Rama / Repositorio objetivo:** `xrp-trading-bot-exp` (`v3.0-unified`)  
**Reutilización de auditorías previas (`00–105`):** [`32_LOTAJE_002_004.md`](32_LOTAJE_002_004.md), [`62_DYNAMIC_POSITION_SIZING.md`](62_DYNAMIC_POSITION_SIZING.md), [`84_P0_EURJPY_HOTFIX_REPORT.md`](84_P0_EURJPY_HOTFIX_REPORT.md), [`85_BROKER_SYMBOL_COMPATIBILITY.md`](85_BROKER_SYMBOL_COMPATIBILITY.md).

---

## 1. Cambios Verificados en `xrp-trading-bot-exp` (`v3.0-unified`)

El historial reciente de commits en `v3.0-unified` (`0493d52` -> `d92ca1c`) consolidó los controles P0 de dimensionamiento:
- Cálculo exacto por tick (`calculate_position_metrics` / `calculate_potential_loss`) considerando `contract_size`, `tick_value`, `tick_size`, `volume_min`, `volume_max`, `volume_step`, `jpy_usd_rate` y `margin_per_lot_usd` (`SymbolSpec` en `backend/risk/adaptive_capital.py`).
- Guard post-normalización `hard_max_lot` en `backend/execution/execution.py` y `max_trade_volume_lots=0.04` / `min=0.01` en todas las ramas de sizing, junto con propagación de `jpy_usd_rate` en `trader.py` (validado en `tests/test_p0_isolated.py`).

---

## 2. Relación con Escala de Capital y Literatura (`CAR15`, `CLE13`)

- Para cuentas pequeñas (`$50–$200`) con `volume_min = 0.01`, el sizing discreto impide fraccionar parciales (`TP1 30% + Runner 70%`) sin cerrar el `100%` de la posición; por ello [`36_TRADING_KNOWLEDGE_BASE.md`](36_TRADING_KNOWLEDGE_BASE.md) (H8) y [`62_DYNAMIC_POSITION_SIZING.md`](62_DYNAMIC_POSITION_SIZING.md) recomiendan trailing puro hasta alcanzar capital compatible con `0.02+` lotes.
- `hard_vmin_risk_cap_pct = 0.02` actúa como freno duro cuando el lote mínimo supera el presupuesto de riesgo permitido.
