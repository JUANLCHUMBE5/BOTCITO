# 111 — V3 Liquidity Intelligence (`BOTXRP v3.0`)

**Módulo:** `backend/v3/intelligence.py` (`LiquidityIntelligenceEngine`)  
**Reutiliza:** Conceptos de liquidez y zonas de `backend/signals/zones.py` y `backend/signals/smc_fvg_fib.py`, unificados de forma estrictamente causal.

---

## 1. Niveles de Liquidez Estructurales

Sobre velas cerradas (`filter_closed_candles`), el motor calcula:
- **PDH / PDL:** Máximo y mínimo del día UTC previo completo (`date < current_date`).
- **PWH / PWL:** Máximo y mínimo de la semana ISO previa completa.
- **Session High / Low:** Ventanas UTC para `ASIA` (`00:00–08:00`), `LONDON` (`07:00–16:00`) y `NY` (`13:00–22:00`).
- **Equal Highs / Equal Lows (EQH/EQL):** Pivotes causales consecutivos dentro de tolerancia `atr * equal_level_atr_mult`.

## 2. Eventos Institucionales y Diferenciación de Volumen

- **Sweep + CHoCH (`LiquiditySweepEvent`):** Mecha que barre un nivel clave (`PDH`, `PDL`, `EQH`, `EQL`, sesión) y cierra dentro del rango, verificando confirmación de `choch_confirmed`.
- **Order Blocks & FVG:** Detección causal de `OrderBlockZone` (vela opuesta previa a desplazamiento `>= 0.8 * ATR`) y `FairValueGap` de 3 velas.
- **Tick Volume CFD vs Volumen Centralizado:** El parámetro `volume_source` distingue `"TICK_VOLUME_CFD"` (`is_tick_volume_proxy=True`, `volume_confidence_weight=0.55`) de `"CENTRALIZED_EXCHANGE"` (`is_tick_volume_proxy=False`, `volume_confidence_weight=1.0`), evitando tratar frecuencia de ticks CFD como volumen ejecutado de libro centralizado.
