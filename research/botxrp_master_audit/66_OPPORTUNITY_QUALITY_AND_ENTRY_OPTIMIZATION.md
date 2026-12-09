# 66. Opportunity Quality & Entry Optimization — Inteligencia de Oportunidades y Contrafactuales

> **Alcance:** Diseño de `OpportunityIntelligence` para capturar, puntuar y auditar oportunidades detectadas, aceptadas y rechazadas con evaluación contrafactual causal (`MFE`, `MAE`, `net_R`), y medición empírica del valor agregado por los filtros actuales.  
> **Evidencia:** [`DELIVERABLES_65_70_SNAPSHOT.txt`](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot-exp/research/botxrp_master_audit/DELIVERABLES_65_70_SNAPSHOT.txt), [`V4_BACKTEST_RESULTS.txt`](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot-exp/research/botxrp_master_audit/V4_BACKTEST_RESULTS.txt), [`adaptive_router.py`](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot-exp/backend/signals/adaptive_router.py).

---

## 1. Diagnóstico: Por Qué Se Pierden Oportunidades y Se Aceptan Trampas

El análisis de los 5 motores y del `AdaptiveStrategyRouter` sobre **99,999 velas M1 por símbolo** revela dos fallas simétricas en la detección tradicional:

1. **Silencio sobre rechazos:** cuando `entry_policy.py` o `trader.py` rechaza una señal (por sesión, spread, HTF o límite de clúster), no queda registro contrafactual de cuánto habría ganado o perdido (`counterfactual_net_r`). Sin contrafactuales, es imposible saber si un filtro protege capital o amputa ganancias.
2. **Métricas verificadas de filtros en Backtester Causal v4:**

| Comparación Contrafactual (Top 6 Mercados) | `n` Trades | `WR` | `PF` | `Exp (R)` | `Sum (R)` | `MaxDD (R)` |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **`AdaptiveRouter` Sin Filtro de Sesión (`NoSessionFilter`)** | 687 | 42.5% | 0.72 | -0.163R | -111.68R | 129.14R |
| **`AdaptiveRouter` Con Filtro de Sesión (`StrictSessions`)** | 360 | 42.2% | 0.79 | -0.118R | -42.50R | 65.33R |
| **Contrafactual de los 327 Trades Rechazados por Sesión** | **327** | **42.8%** | — | **-0.212R** | **-69.18R** | — |
| **Holdout 30% OOS (`StrictSessions` vs `NoSessionFilter`)** | 109 vs 207 | 44.0% vs 47.3% | **1.04** vs 0.99 | **+0.022R** vs -0.007R | **+2.43R** vs -1.45R | **19.40R** |

**Conclusión contrafactual:** el filtro estricto de sesiones (`America/Lima`) evitó **327 operaciones** cuyo resultado contrafactual neto fue **`-69.18R`** (`-0.212R/trade`), reduciendo el `MaxDD` del portafolio prácticamente a la mitad (`129.14R -> 65.33R`).

### Desglose de Rechazos del `AdaptiveStrategyRouter` (Muestra Completa)
En la simulación causal sobre los 6 mercados, las compuertas del router registraron:
- **Bloqueos por sesión horaria:** `~9,213` evaluaciones fuera de ventana operativa (principalmente `00:00–07:59` y `12:00–23:59` Lima según mercado).
- **Sin señal candidata en el régimen activo:** `1,355` (`RANGE_MEAN_REVERT` sin motor elegible: `848`; `EXHAUSTION_EXTREME`: `376`; `COMPRESSION_SQUEEZE`: `158`).
- **Circuit breakers y exposición:** `daily_loss_limit_reached` (`566`), `symbol_session_paused_2_losses` (`383`), `symbol_already_open` (`212`), `cluster_cap_US_INDICES_open` (`80`), `max_concurrent_positions` (`15`).
- **Microestructura y costos:** `spread_sl_too_high` (`192`), `regime_NO_TRADE_TOXIC` (`92`).

---

## 2. Arquitectura de `OpportunityIntelligence`

Cada cierre de vela M5 evaluado por `ContinuousMarketIntelligence` genera un registro inmutable `OpportunityRecord` tanto para **oportunidades aceptadas** como **rechazadas**:

```python
OpportunityRecord(
    opportunity_id="USTECm_2026-11-20T14:35:00Z_trend_following",
    symbol="USTECm",
    timestamp_utc="2026-11-20T14:35:00Z",
    regime="TREND_STRONG",
    candidate_engines=["trend_following", "intraday_zbr"],
    selected_engine="trend_following",
    direction="LONG",
    entry_price=20150.0,
    sl_distance=30.0,
    spread_sl_ratio=0.027,
    status="ACCEPTED" | "REJECTED",
    rejection_reason="",  # e.g. "cluster_cap_US_INDICES_open:US500m"
    confluence_tags=["intraday_zbr"],
    # Rellenado asíncronamente al cumplirse horizonte (e.g. +90m / +240m):
    counterfactual_mfe_r=None,
    counterfactual_mae_r=None,
    counterfactual_net_r=None,
)
```

### 2.1 Evaluación Contrafactual Asíncrona (`ShadowEvaluator`)
- Para toda oportunidad con `status="REJECTED"`, un evaluador en segundo plano (sin impacto en el hilo de órdenes) monitorea las velas M1 reales posteriores hasta `max_bars_m1` usando exactamente las mismas reglas pesimistas de `simulate_trade_m1` (SL evaluado antes que TP, spread + slippage real).
- Esto permite calcular semanalmente el **Filter Value Added (`FVA`)** por cada regla de rechazo:
  $$\text{FVA}_{\text{regla}} = -\mathbb{E}[\text{counterfactual\_net\_r} \mid \text{rechazo}=\text{regla}]$$
  - Si $\text{FVA}_{\text{regla}} > 0$: la regla está filtrando trades perdedores (mantener).
  - Si $\text{FVA}_{\text{regla}} < 0$ con $n \ge 50$: la regla está bloqueando trades ganadores (relajar o recalibrar).

---

## 3. Reglas de Optimización de Entrada Derivadas de la Evidencia

1. **Priorizar `Trend Following` (`+0.413R` Holdout) e `Intraday ZBR` (`+0.146R` Holdout):** representan el 100% de la expectativa positiva verificada en Holdout OOS.
2. **Desactivar o restringir `Scalping` (`-0.514R` Holdout) y `Trend Reversal` (`-0.334R` Holdout) en fase inicial:** sus costos relativos (`spread/SL`) y tasa de falsos quiebres destruyen expectancy fuera de muestra.
3. **Respetar `spread_sl_ratio <= 10%` (índices/oro) y `<= 12%` (FX):** evita entradas donde la fricción consume más del 20% del movimiento esperado al primer parcial.
4. **Evitar re-entradas sobre el mismo `zone_id`:** previene duplicar pérdidas en zonas ya barridas (`consumed_zone_ids` en `AdaptiveStrategyRouter`).
