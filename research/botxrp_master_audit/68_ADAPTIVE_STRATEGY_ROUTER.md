# 68. Adaptive Strategy Router — Implementación y Validación Experimental

> **Alcance:** Documentación técnica y validación causal del [`AdaptiveStrategyRouter`](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot-exp/backend/signals/adaptive_router.py) implementado en `xrp-trading-bot-exp`, junto con su suite de pruebas [`test_adaptive_router.py`](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot-exp/tests/test_adaptive_router.py).  
> **Evidencia:** [`DELIVERABLES_65_70_SNAPSHOT.txt`](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot-exp/research/botxrp_master_audit/DELIVERABLES_65_70_SNAPSHOT.txt).

---

## 1. Arquitectura Implementada (`backend/signals/adaptive_router.py`)

El `AdaptiveStrategyRouter` coordina los **5 motores** (`scalping`, `intraday_zbr`, `trend_following`, `momentum_breakout`, `trend_reversal`) mediante un pipeline determinístico de **5 compuertas**:

1. **Gate 0 — Pre-flight Operativo:** bloquea mercados experimentales (`BTCUSDTm` salvo `allow_experimental=True`), circuit breaker diario (`daily_realized_r <= -3.0R`), pausa por 2 pérdidas consecutivas en sesión, ventanas horarias bloqueadas en `America/Lima`, y verifica viabilidad matemática de cuenta pequeña (`min_lot_risk_usd / equity_usd <= max_risk_pct_per_trade`).
2. **Gate 1 — Clasificador de Régimen (`classify_regime`):** clasifica cada símbolo en 6 regímenes mutuamente excluyentes usando exclusivamente datos cerrados (`NO_TRADE_TOXIC`, `EXHAUSTION_EXTREME`, `COMPRESSION_SQUEEZE`, `TREND_STRONG`, `TREND_MODERATE`, `RANGE_MEAN_REVERT`).
3. **Gate 2 — Matriz Mercado × Régimen (`REGIME_ENGINE_PRIORITY` × `MarketProfile.allowed_engines`):** filtra qué motores pueden operar en cada mercado y régimen.
4. **Gate 3 — Arbitraje de Conflictos:**
   - Conflicto direccional (`LONG` vs `SHORT` entre motores elegibles): **abstención inmediata (`directional_conflict`)**.
   - Misma dirección: selecciona el motor de mayor prioridad del régimen y registra los demás en `confluence_tags` sin duplicar riesgo.
5. **Gate 4 — Portafolio, Clústeres y Costos:**
   - `spread_sl_ratio <= max_spread_sl_ratio` (`0.10` en índices/oro, `0.12` en FX/BTC).
   - Máximo `1` posición simultánea en todo el clúster `US_INDICES` (`USTECm, US500m, US30m`).
   - Reducción a `0.5x` en exposición paralela `USD_ANTI`/`EUR_USD`/`EUR_JPY` en la misma dirección.
   - Máximo `2` posiciones simultáneas (`equity < $500`) o `3` (`equity >= $500`), cooldown direccional y deduplicación por `zone_id`.

---

## 2. Resultados de Pruebas Unitarias (`pytest`)

Ejecución verificada en `xrp-trading-bot-exp`:
```
python -m pytest tests/test_adaptive_router.py -v
4 passed in 2.17s
```
Casos cubiertos:
- `test_regime_classification_all_six`: valida los 6 regímenes mutuamente excluyentes.
- `test_routes_all_five_engines_to_proper_regimes_and_exits`: valida el enrutamiento y `ExitProfile` de los 5 motores.
- `test_directional_conflict_abstains_and_same_dir_picks_priority`: valida abstención ante conflicto y arbitraje por prioridad.
- `test_session_small_account_cluster_and_circuit_breakers`: valida sesiones Lima, bloqueo de `XAUUSDm` en cuenta `$100`, límite de clúster `US_INDICES`, reducción `0.5x` en `EURUSDm+XAUUSDm`, circuit breaker `-3.0R` y aislamiento experimental de `BTCUSDTm`.

---

## 3. Validación Experimental en Backtester Causal v4 (Top 6 Mercados, `Equity=$500`)

| Métrica / Esquema de Validación | `n` | `WR` | `PF` | `Exp (R)` | `Sum (R)` | `MaxDD (R)` |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **Baseline `C0_ZBR_Actual` (OOS 40%)** | 2,021 | 45.8% | 0.56 | -0.199R | — | 408.92R |
| **`AdaptiveRouter` ALL (Top 6)** | 360 | 42.2% | 0.79 | -0.118R | -42.50R | 65.33R |
| **`AdaptiveRouter` Holdout 30% OOS (Top 6)** | **109** | **44.0%** | **1.04** | **+0.022R** | **+2.43R** | **19.40R** |
| **`AdaptiveRouter` Purged 5-Fold CV (embargo=15)** | 360 | 41.8% | 0.84 | -0.123R | — | — |
| **Walk-Forward Fold 1** | 72 | 38.9% | 0.69 | -0.195R | -14.07R | — |
| **Walk-Forward Fold 2** | 72 | 44.4% | 0.61 | -0.202R | -14.53R | — |
| **Walk-Forward Fold 3** | 72 | 31.9% | 0.41 | -0.419R | -30.15R | — |
| **Walk-Forward Fold 4 (Más reciente)** | **72** | **52.8%** | **1.71** | **+0.303R** | **+21.83R** | — |

### Desglose por Motor dentro del Router (Holdout 30% OOS)
- **`trend_following`:** `n=39 | WR=53.8% | PF=2.03 | Exp=+0.413R` (**motor líder**).
- **`intraday_zbr`:** `n=32 | WR=59.4% | PF=1.32 | Exp=+0.146R` (**segundo motor rentable**).
- **`momentum_breakout`:** `n=4 | WR=25.0% | PF=0.10 | Exp=-0.251R` (muestra insuficiente en compresión).
- **`trend_reversal`:** `n=32 | WR=31.2% | PF=0.49 | Exp=-0.334R` (arrastre negativo; candidato a desactivación en Fase 1).
- **`scalping`:** `n=3 | WR=0.0% | PF=0.00 | Exp=-0.514R` (arrastre negativo; desactivar en Fase 1).
