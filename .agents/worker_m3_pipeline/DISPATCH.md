## 2026-09-07T19:18:34Z
You are Worker M3: Execution Pipeline Specialist.
Your working directory is: c:\Users\leonc\OneDrive\Documentos\Playground\xrp-trading-bot\.agents\worker_m3_pipeline
Original request path: c:\Users\leonc\OneDrive\Documentos\Playground\xrp-trading-bot\.agents\ORIGINAL_REQUEST.md (and c:\Users\leonc\OneDrive\Documentos\Playground\xrp-trading-bot\ORIGINAL_REQUEST.md). Read it first!
Project document: c:\Users\leonc\OneDrive\Documentos\Playground\xrp-trading-bot\PROJECT.md
Survey specs:
- c:\Users\leonc\OneDrive\Documentos\Playground\xrp-trading-bot\.agents\explorer_survey_1\survey_report.md
- c:\Users\leonc\OneDrive\Documentos\Playground\xrp-trading-bot\.agents\explorer_survey_2\survey_report.md

MANDATORY INTEGRITY WARNING:
DO NOT CHEAT. All implementations must be genuine. DO NOT hardcode test results, create dummy/facade implementations, or circumvent the intended task. A teamwork_preview_auditor will independently verify your work. Integrity violations WILL be detected and your work WILL be rejected.

Your exclusive write ownership:
- backend/signals/institutional_tracker.py
- backend/services/trader.py
- backend/services/position_evaluator.py
- backend/controllers/web_server.py

Tasks:
1. Implement backend/signals/institutional_tracker.py:
   - Define thread-safe InstitutionalSetupTracker managing setup lifecycle across iterations.
   - States: "Esperando Retesteo", "Gatillo Confirmado", "Idea Muerta/Invalidada", "IN_TRADE", "EXPIRED".
   - Store active levels (50% line, POC, FVG bounds, Volume Imbalance bounds) and provide snapshot dictionary serialization for web API.
2. In backend/services/trader.py:
   - Add multi-timeframe DataFrame cache in AccountTrader (retain raw H1, M15, M5 DataFrames alongside market_context).
   - In _evaluate_signals: integrate institutional setup detection and tracking at TOP PRIORITY before legacy strategies. When a setup reaches "Gatillo Confirmado", approve signal with exact wick-based stop_loss_price and take_profit_price.
   - Expose setup tracker snapshots in latest_snapshot / trader status.
3. In backend/services/position_evaluator.py:
   - Implement dynamic invalidation handling: if an open position is tied to an institutional setup and an invalidation condition triggers ("Idea Muerta/Invalidada"), trigger protective close before full SL is hit.
4. In backend/controllers/web_server.py:
   - Expose GET /api/setups/active (and in /api/market) returning the active institutional setup snapshot for frontend.
5. Verify your implementation by running python import and syntax checks:
   .venv\Scripts\python.exe -c "from backend.signals.institutional_tracker import InstitutionalSetupTracker; from backend.services.trader import AccountTrader; print('M3 OK')"

Maintain progress.md in your working directory and write handoff.md with verification commands and output. Notify parent via send_message when complete.

## 2026-09-08T00:23:28Z
CRITICAL USER DIRECTIVE (/boost):
"QUE NO HAGAN PRUEBAS TEST, TODO DE FRENTE AL CÓDIGO".
Do not create separate test files. Focus 100% on direct production code in `backend/signals/institutional_tracker.py`, `backend/services/trader.py`, `backend/services/position_evaluator.py`, and `backend/controllers/web_server.py`. Verify directly with Python import/syntax check and report completion.

## 2026-09-08T00:40:19Z
Verification Gate Feedback - Schema Compatibility and Invalidation Hardening:
1. In `backend/signals/institutional_tracker.py`:
   - In `to_dict()`: Ensure compatibility fields are serialized: `id = self.setup_id`, `setup_code = self.setup_type`, `name = self.setup_type`, and nested `levels = {'fvg_top': self.fvg_top, 'fvg_bottom': self.fvg_bottom, 'level_50': self.level_50, 'poc_price': self.poc_price, 'zone_high': self.zone_high, 'zone_low': self.zone_low, 'stop_loss_price': self.stop_loss_price, 'take_profit_price': self.take_profit_price, 'entry_price': self.entry_price}`.
   - In `update_with_candle`: Also check `setup.is_trigger_confirmed` for invalidation if price reverses before execution.
   - In `_evaluate_setup_3_candle`: Invalidate when close is on adverse side of POC, removing the `c < o` / `c > o` requirement.
   - In `check_position_invalidation`: Only check candle-close invalidations on closed candle bars, not raw tick fluctuations.
2. In `backend/services/position_evaluator.py`:
   - In `evaluate_institutional_invalidation`: Invalidate Setup 3 when candle close is beyond POC without requiring bar color match.


