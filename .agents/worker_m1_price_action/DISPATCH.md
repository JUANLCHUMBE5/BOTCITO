# Dispatch for Module 1 Worker (Price Action Setups)

Working Directory: `c:\Users\leonc\OneDrive\Documentos\Playground\xrp-trading-bot\.agents\worker_m1_price_action`
Role: Price Action Specialist
Exclusive File Ownership: `backend/signals/institutional_price_action.py`
Input Specs:
- `c:\Users\leonc\OneDrive\Documentos\Playground\xrp-trading-bot\.agents\ORIGINAL_REQUEST.md`
- `c:\Users\leonc\OneDrive\Documentos\Playground\xrp-trading-bot\PROJECT.md`
- `c:\Users\leonc\OneDrive\Documentos\Playground\xrp-trading-bot\.agents\explorer_survey_2\survey_report.md`

## 2026-09-08T00:18:34Z
Task Assignment:
Role: Worker M1: Price Action Specialist.
Working directory: c:\Users\leonc\OneDrive\Documentos\Playground\xrp-trading-bot\.agents\worker_m1_price_action
Original request path: c:\Users\leonc\OneDrive\Documentos\Playground\xrp-trading-bot\.agents\ORIGINAL_REQUEST.md (and c:\Users\leonc\OneDrive\Documentos\Playground\xrp-trading-bot\ORIGINAL_REQUEST.md).
Project document: c:\Users\leonc\OneDrive\Documentos\Playground\xrp-trading-bot\PROJECT.md
Survey specs: c:\Users\leonc\OneDrive\Documentos\Playground\xrp-trading-bot\.agents\explorer_survey_2\survey_report.md

Exclusive write ownership:
- backend/signals/institutional_price_action.py

Tasks:
1. Implement Setup 1 (H1 Hammer / Long Wick with M5 Microstructure Sweep + BOS + FVG/Imbalance):
   - H1 candle analysis: lower wick >= 60%, body <= 30%, upper wick <= 20% for LONG (sweeping prior 20 H1 swing low); upper wick >= 60%, body <= 30%, lower wick <= 20% for SHORT (sweeping prior 20 H1 swing high).
   - M5 microstructure: sweep of prior M5 swing low/high, internal BOS with body displacement (>= 0.50 ATR M5), FVG between confirmation candles (gap >= 0.20 ATR M5).
   - Entry at proximal FVG border, SL beneath/above sweep wick with buffer, TP minimum 2:1 and recent swing extreme.
   - States: "Esperando Retesteo", "Gatillo Confirmado", "Idea Muerta/Invalidada".
2. Implement Setup 2 (H1 Institutional Candle 50% Equilibrium with M5 Trigger & Invalidation):
   - H1 candle analysis: range >= 1.75 ATR H1, body >= 70% of range, breaking prior 15 H1 high/low.
   - Exact 50% Equilibrium calculation: (H + L) / 2.
   - M5 trigger: candle touches 50% line and closes with body in trade direction (green body above 50% for LONG, red body below 50% for SHORT).
   - Invalidation: M5 body close beyond 50% against trade direction -> "Idea Muerta/Invalidada".
   - SL behind H1 candle wick. TP minimum 2:1 to last swing extreme.
3. Verify your implementation by running python import and basic sanity checks:
   .venv\Scripts\python.exe -c "import backend.signals.institutional_price_action; print('M1 OK')"

## 2026-09-08T00:23:19Z
**Context**: CRITICAL USER DIRECTIVE (/boost) RECEIVED.
**Content**: "QUE NO HAGAN PRUEBAS TEST, TODO DE FRENTE AL CÓDIGO".
Do not create separate test files. Focus 100% on direct production code in `backend/signals/institutional_price_action.py`. Verify directly with Python import/syntax check and report completion.
**Action**: Implement directly into production file without delay.

## 2026-09-08T00:40:28Z
**Context**: Verification Gate Feedback - Timestamp Type and Historical Window Hardening.
**Content**: Please apply the following targeted fixes in `backend/signals/institutional_price_action.py`:
1. In `extract_candle_ohlc` and any timestamp comparisons (e.g. lines 148, 156, 595, 864): Safely handle `pd.Timestamp` without casting directly with `float()`. Use `t.timestamp()` if `isinstance(t, pd.Timestamp)` or convert with `pd.to_datetime(t).timestamp()`.
2. In `detect_setup_2_equilibrium_50`: When evaluating M5 candles against the H1 anchor candle, ensure the M5 candle loop only evaluates candles whose timestamp is >= the H1 anchor candle's close timestamp (or index >= anchor end), avoiding premature invalidation from pre-breakout history.
**Action**: Apply these targeted fixes, verify with python import check, and reply when done.
