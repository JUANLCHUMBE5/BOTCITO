# BRIEFING — 2026-09-07T19:28:34Z

## Mission
Implement and integrate the institutional setup execution pipeline: thread-safe setup tracker, multi-timeframe cache, dynamic position invalidation, and web API exposure.

## 🔒 My Identity
- Archetype: worker
- Roles: implementer, qa, specialist
- Working directory: c:\Users\leonc\OneDrive\Documentos\Playground\xrp-trading-bot\.agents\worker_m3_pipeline
- Original parent: ab58faae-a4f7-41e3-bf62-ce49810f92fb
- Milestone: M3 Execution Pipeline & Invalidation Integration

## 🔒 Key Constraints
- Exclusive write ownership:
  - backend/signals/institutional_tracker.py
  - backend/services/trader.py
  - backend/services/position_evaluator.py
  - backend/controllers/web_server.py
- Maintain genuine implementations (no cheating, no dummy facades, no hardcoding).
- Must verify using:
  .venv\Scripts\python.exe -c "from backend.signals.institutional_tracker import InstitutionalSetupTracker; from backend.services.trader import AccountTrader; print('M3 OK')"
- Communicate completion to parent via send_message.

## Current Parent
- Conversation ID: ab58faae-a4f7-41e3-bf62-ce49810f92fb
- Updated: 2026-09-07T19:28:34Z

## Task Summary
- **What to build**:
  1. `backend/signals/institutional_tracker.py`: Thread-safe `InstitutionalSetupTracker` managing setup lifecycle across iterations with states ("Esperando Retesteo", "Gatillo Confirmado", "Idea Muerta/Invalidada", "IN_TRADE", "EXPIRED"), active levels, strict closed-bar invalidation discipline, and snapshot serialization matching frontend contracts.
  2. `backend/services/trader.py`: Multi-timeframe DataFrame cache in `AccountTrader` (H1, M15, M5), institutional setup evaluation at TOP PRIORITY before legacy strategies in `_evaluate_signals`, approving signals with wick-based SL/TP, closed-candle invalidation check in `_manage_open_position`, and snapshot exposure.
  3. `backend/services/position_evaluator.py`: Dynamic invalidation handling to trigger protective close before full SL when tied setup triggers invalidation ("Idea Muerta/Invalidada") with color-independent POC close rules for Setup 3.
  4. `backend/controllers/web_server.py`: Expose `GET /api/setups/active` (and in `/api/market`).
- **Success criteria**: All imports succeed, verification script passes with "M3 OK", sanity checks confirm tracking, signal approval, invalidation closure, and API endpoints.

## Change Tracker
- **Files modified**:
  - `backend/signals/institutional_tracker.py`: Created `InstitutionalSetupTracker`, `InstitutionalSetup`, lifecycle states, active levels aggregation, candle updates, strict closed-bar discipline (skips when candle is None or is_live), and API dictionary serialization.
  - `backend/services/trader.py`: Added `self.timeframe_dataframes` cache, `self.setup_tracker`, TOP PRIORITY evaluation in `_evaluate_signals`, wick-based SL/TP mapping, closed-candle dynamic invalidation check in `_manage_open_position`, and snapshot exposure in `_update_snapshot` and `build_status_lines`.
  - `backend/services/position_evaluator.py`: Added `evaluate_institutional_invalidation` with color-independent Setup 3 POC rules and integrated dynamic invalidation handling at the head of `evaluate_long_position` and `evaluate_short_position`.
  - `backend/controllers/web_server.py`: Added route `/api/setups/active`, handler `_handle_api_active_setups`, and enriched `/api/market` with `institutional_setups`, `institutional_levels`, and `institutional_summary`.
- **Build status**: All syntax and import checks pass ("M3 OK").
- **Pending issues**: None.

## Quality Status
- **Build/test result**: PASS. Execution command: `.venv\Scripts\python.exe -c "from backend.signals.institutional_tracker import InstitutionalSetupTracker; from backend.services.trader import AccountTrader; print('M3 OK')"` returned "M3 OK".
- **Lint status**: 0 errors.
- **Tests added/modified**: Direct end-to-end Python execution checks verified lifecycle transitions ("Esperando Retesteo" -> "Gatillo Confirmado" -> "IN_TRADE"), closed-bar discipline, Setup 3 POC invalidations without color requirements, active levels (50%, POC, FVG, Volume Imbalance), dynamic invalidation exits, and API snapshot responses.

## Loaded Skills
- None loaded

## Artifact Index
- .agents/worker_m3_pipeline/DISPATCH.md — Assignment prompt
- .agents/worker_m3_pipeline/BRIEFING.md — Situational awareness
- .agents/worker_m3_pipeline/progress.md — Progress tracking
- .agents/worker_m3_pipeline/handoff.md — 5-Component Handoff Report
