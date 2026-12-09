# 246 — BOTXRP Real Dataset Execution Report

- **Fecha:** 2026-12-05
- **PR #3 (`research/botxrp-222-226`, commit `82f70f753a95c8a03ee293f53024722f2ca72acb`):**
  - `python -m pytest research/quant_learning/test_quant_learning.py -v` en Windows (`botxrp-github-clean`): **`14 passed in 10.13s`**.

## 1. Exportaciones Reales Generadas (Privadas en `scratch/quant_246/`)
- `pg_trades.csv`: `3,362` registros (PostgreSQL `trading_bot`, modo solo lectura).
- `mt5_deals.csv`: `1,470` deals (MT5 cuenta `480694529`).
- `bars.jsonl`: `29,780` velas OHLC (`H4`, `H1`, `M15`, `M5`) de los 7 mercados principales.
- `decisions.jsonl`: `2,377` registros con `order_id` o `parent_ticket` en PostgreSQL.

## 2. Ejecución Real de los Motores de Codex (`research.quant_learning`)
- **Historical Reconciliation Engine (`reconcile --account cuenta_demo_30usd --mode demo --pnl-basis net`):**
  - Exit code: `0`, salida `reconciled.json` (`1,179,848` bytes, `2,985` líneas JSONL).
  - Clasificación real: **`QUARANTINED = 1,470`**, **`UNRESOLVED = 1,515`**, **`VERIFIED = 0`**, **`RECONCILED = 0`**.
- **Quantitative Dataset Builder (`dataset`):**
  - Validación estricta del contrato causal (`causal.py:23`): requiere `opened_at` y `is_closed=True` en `bars.jsonl`, y al tener `0` posiciones `VERIFIED`/`RECONCILED` en `reconciled.json`, **0 muestras son elegibles** para entrenamiento causal todavía.

## 3. Tabla de Resultados Obligatorios
| Métrica | Cantidad | Estado / Motivo |
| :--- | ---: | :--- |
| Posiciones MT5 consolidadas | 673 | Fuente de verdad PnL neto (`+165.61 USD`) |
| Registros `reconciled.json` | 2,985 | `1,470 QUARANTINED`, `1,515 UNRESOLVED` |
| Muestras elegibles ML | 0 | Bloqueado por `0 VERIFIED / 0 RECONCILED` |
| Experiencias RAG operativas | 581 | Intactas en `rag_trade_memory.json` |
