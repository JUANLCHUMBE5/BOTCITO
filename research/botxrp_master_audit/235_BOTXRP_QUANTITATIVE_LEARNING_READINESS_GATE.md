# 235 — BOTXRP Quantitative Learning Readiness Gate

- **Fecha:** 2026-12-05
- **Veredicto Final:** **`REQUIRES_RECONCILIATION`** (para entrenamiento ML directo sobre `positions`/`trades` de PostgreSQL debido a `835` registros `desync` sin `parent_ticket` poblado; las `673` posiciones consolidadas de MT5 son aptas como fuente de verdad de PnL neto).

## 1. Reconciliación Exacta (`673` MT5 vs PostgreSQL)
- **MT5 (`history_deals_get`, `480694529`):** `1,470` deals / `1,464` órdenes -> **`673` posiciones cerradas consolidadas** (`Neto = +165.61 USD`).
- **PostgreSQL (`trading_bot`):** `positions=828`, `trades=3,362` (`835` con `reason ILIKE '%desync%'`).
- **Distribución:**
  - `VERIFIED`: `13` tickets únicos con `parent_ticket` en `trades` (`13/13` coincidentes en MT5).
  - `RECONCILED`: `660` posiciones cerradas consolidadas adicionales en MT5.
  - `QUARANTINED` / `UNRESOLVED`: `835` registros `desync` en `trades` sin `parent_ticket` (requieren mapeo por timestamp/símbolo o exclusión).

## 2. Tabla por los 7 Mercados (MT5 Consolidado)

| Mercado | N | Win Rate | Profit Factor | Expectancy (USD) | Neto (USD) | Drawdown (USD) | Avg Win (USD) | Avg Loss (USD) |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `USTECm` | 52 | 55.8% | 1.67 | +1.83 | +95.36 | 67.24 | +8.21 | -6.20 |
| `US500m` | 59 | 66.1% | 1.06 | +0.14 | +8.27 | 78.99 | +3.89 | -7.17 |
| `US30m` | 33 | 48.5% | 1.22 | +0.50 | +16.48 | 34.73 | +5.73 | -4.42 |
| `XAUUSDm` | 48 | 45.8% | 1.43 | +1.47 | +70.43 | 47.30 | +10.66 | -6.31 |
| `EURUSDm` | 35 | 74.3% | 2.23 | +1.64 | +57.36 | 23.94 | +4.01 | -5.20 |
| `EURJPYm` | 43 | 48.8% | 1.30 | +0.72 | +30.87 | 34.86 | +6.40 | -4.70 |
| `BTCUSDTm` | 110 | 48.2% | 0.96 | -0.03 | -3.72 | 24.19 | +1.85 | -1.79 |

## 3. Comparación LONG vs SHORT (MT5 Consolidado, `N=673`)

| Dirección | N | Win Rate | Profit Factor | Expectancy (USD) | Neto (USD) | Drawdown (USD) | Avg Win (USD) | Avg Loss (USD) |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `LONG` | 366 | 41.5% | 1.27 | +0.40 | +147.07 | 131.61 | +4.56 | -2.57 |
| `SHORT` | 307 | 39.7% | 1.04 | +0.06 | +18.54 | 164.03 | +3.66 | -2.31 |

## 4. Muestras Elegibles y Partición Temporal
- **RAG (`rag_trade_memory.json`):** `581` entradas operativas intactas.
- **ML:** `673` posiciones consolidadas MT5 (no equivalen a `673` muestras independientes por correlación temporal).
- **Partición recomendada:** 60% entrenamiento / 20% validación (*Purged CV* con embargo) / 20% *holdout* temporal independiente.
