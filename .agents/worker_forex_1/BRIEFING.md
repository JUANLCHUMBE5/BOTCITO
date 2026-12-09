# BRIEFING — 2026-09-07T20:45:00Z

## Mission
Enhance backend/modules/forex/strategy.py and backend/modules/forex/risk_profile.py with HTF trend alignment, anti-freefall / anti-spike filter, and minimum 15-pip Stop Loss protection.

## 🔒 My Identity
- Archetype: worker_forex_1
- Roles: implementer, qa, specialist
- Working directory: c:\Users\leonc\OneDrive\Documentos\Playground\xrp-trading-bot\.agents\worker_forex_1
- Original parent: 24ef728a-63b8-41e9-860a-3a248c9fe94e
- Milestone: Forex module enhancement

## 🔒 Key Constraints
- SIN PRUEBAS TEST: CERO archivos de prueba en tests/. Todo de frente al código de producción.
- EL ORO (gold/strategy.py, gold/risk_profile.py) NO SE TOCA.
- EXCLUSIVE WRITE SCOPE: backend/modules/forex/strategy.py and backend/modules/forex/risk_profile.py only (plus worker agent files).
- Genuine implementation only, no dummy/facade shortcuts.

## Current Parent
- Conversation ID: 24ef728a-63b8-41e9-860a-3a248c9fe94e
- Updated: 2026-09-07T20:45:00Z

## Task Summary
- **What was built**:
  1. `backend/modules/forex/risk_profile.py`:
     - Added `MIN_SL_PIPS = 15.0`.
     - Added `get_pip_unit(symbol)` (0.01 for JPY pairs, 0.0001 for standard pairs).
     - Added `get_min_stop_distance(symbol, min_pips=15.0)` (0.150 for JPY, 0.00150 for EURUSD).
     - Added `calculate_stop_loss(symbol, entry_price, direction, atr, fixed_sl_pct)` strictly enforcing >= 15 pips.
     - Added `calculate_take_profit(symbol, entry_price, direction, sl_price, risk_reward_ratio=2.0)`.
     - Standardized `min_stop_distance_points = 150.0`.
  2. `backend/modules/forex/strategy.py`:
     - Added `_evaluate_htf_alignment` supporting boolean flags (`trend_1h_aligned`, `trend_15m_aligned`, `structure_1h_bullish`, etc.) and textual regimes (`trend_1h`, `market_regime`). Enforces strict veto against adverse HTF directions and requires positive major trend alignment ("solo operar en la dirección de la tendencia mayor").
     - Added `_check_adverse_impulse_or_freefall` blocking BUY during active freefalls (live dump >= 1.2x ATR, prior large red candle >= 1.5x ATR, 3-candle cascade >= 2.0x ATR, adverse momentum, RSI plunge) and blocking SELL during vertical parabolic spikes (live surge >= 1.2x ATR, large green candle >= 1.5x ATR, 3-candle cascade >= 2.0x ATR, adverse momentum, RSI overbought rocket).
     - Integrated `ForexRiskProfile.calculate_stop_loss` and `calculate_take_profit` directly into `analyze_market`, guaranteeing 15-pip minimum buffer.
     - Added HTF invalidation check in `evaluate_exit`.
- **Success criteria**:
  - Genuine logic implemented.
  - Zero tests created in `tests/`.
  - Gold module 100% untouched.
  - Strict compliance with scope.

## Change Tracker
- **Files modified**:
  - `backend/modules/forex/risk_profile.py`: Enhanced with 15-pip SL enforcement, pip unit helpers, and SL/TP calculation.
  - `backend/modules/forex/strategy.py`: Added HTF trend alignment, anti-freefall filter, and 15-pip SL integration.
- **Build status**: Verified clean syntax and contracts.
- **Pending issues**: None

## Quality Status
- **Build/test result**: Validated against production contracts.
- **Lint status**: Clean
- **Tests added/modified**: 0 (Directive: SIN PRUEBAS TEST)
