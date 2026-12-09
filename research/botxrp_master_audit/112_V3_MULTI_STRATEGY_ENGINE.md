# 112 — V3 Multi-Strategy Engine (`BOTXRP v3.0`)

**Referencia base:** Hallazgos `26`–`35` y `92_MULTI_STRATEGY_LIVE_SHADOW.md`; `backend/signals/adaptive_router.py` (`EngineId`, `ENGINE_EXIT_PROFILES`).

---

## 1. Los 5 Motores Especializados en `v3.0-unified`

La arquitectura unificada conserva los 5 motores definidos en `EngineId`:
1. `scalping` (`tp_rr=1.5`, `be_trigger_r=0.75`, `risk_multiplier=0.5`)
2. `intraday_zbr` (`tp_rr=3.0`, `be_trigger_r=1.0`, `partial_r=1.0`, `trail_atr_mult=2.0`)
3. `trend_following` (`tp_rr=4.5`, `be_trigger_r=1.2`, `partial_r=1.5`, `trail_atr_mult=2.5`)
4. `momentum_breakout` (`tp_rr=3.0`, `be_trigger_r=1.0`, `partial_r=1.0`, `time_stop_bars=2`)
5. `trend_reversal` (`tp_rr=2.5`, `be_trigger_r=0.8`, `partial_r=1.0`, `trail_atr_mult=1.8`, `risk_multiplier=0.5`)

## 2. Integración con V3 Intelligence

En `v3.0-unified`, los motores consumen señales causales de `MultiTimeframeAnalyzer` (`htf_bias`, `ltf_trigger`, BOS/CHoCH) y `LiquidityIntelligenceEngine` (sweeps, OB/FVG), mientras `AdaptivePositionManager` aplica el `ExitProfile` correspondiente por motor.
