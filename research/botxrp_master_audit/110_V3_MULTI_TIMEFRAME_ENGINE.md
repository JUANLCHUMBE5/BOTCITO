# 110 — V3 Multi-Timeframe Engine (`BOTXRP v3.0`)

**Módulo:** `backend/v3/intelligence.py` (`MultiTimeframeAnalyzer`)  
**Reutiliza:** `backend/signals/indicators.py` (`add_indicators`), `backend/signals/timeframes.py` (convención causal sin look-ahead).

---

## 1. Arquitectura Base y Temporalidades Opcionales

- **Base obligatoria:** `H4`, `H1`, `M15`, `M5`.
- **Opcionales:** `D1`, `H2`, `M30`, `M3`, `M1`.

Cada temporalidad se filtra primero con `filter_closed_candles(..., drop_last_incomplete=...)` para garantizar que ninguna vela abierta (`is_closed == False`) contamine EMAs, ADX, ATR, RSI ni pivotes.

## 2. Causalidad en Swings, BOS, CHoCH y Secuencia Estructural

- Un swing high/low en el índice `i` con confirmación derecha `right_bars` solo es visible cuando `i <= len(df) - 1 - right_bars` (`_causal_swings`).
- Con los pivotes confirmados se clasifican:
  - `structure_sequence`: `HH_HL`, `LH_LL` o `MIXED`.
  - `bos_bullish` / `bos_bearish`: ruptura en continuación de estructura.
  - `choch_bullish` / `choch_bearish`: primera ruptura contra la secuencia previa (`LH_LL` -> alza o `HH_HL` -> baja).
- Se consolidan `htf_bias` (`H4`/`H1`), `ltf_trigger` (`M5`/`M15`) y `alignment_score` (`0.0`–`1.0`).
