# Project: Institutional Trading Engine & Real-Time Web Visualizer

## Architecture
Layered institutional trading architecture integrated into existing multi-timeframe bot:
- **Price Action Engine (`backend/signals/institutional_price_action.py`)**:
  - Setup 1: H1 Hammer / Long Wick with M5 Microstructure (Sweep + BOS + FVG/Imbalance).
  - Setup 2: H1 Institutional Candle 50% Equilibrium with M5 Trigger & Invalidation.
- **Volume & Imbalance Engine (`backend/signals/institutional_volume.py`)**:
  - Setup 3: Fixed Range Volume Profile (FRVP) & Point of Control (POC) with trigger & invalidation.
  - Setup 4: M15 Volume Imbalance (Body gap) with retest trigger & risk management.
- **State Machine & Coordinator (`backend/signals/institutional_tracker.py`)**:
  - Thread-safe lifecycle tracking: `WAITING_RETEST` ("Esperando Retesteo"), `TRIGGER_CONFIRMED` ("Gatillo Confirmado"), `IDEA_INVALIDATED` ("Idea Muerta/Invalidada"), `IN_TRADE`, `EXPIRED`.
- **Execution Pipeline (`backend/services/trader.py`, `backend/services/position_evaluator.py`, `backend/execution/execution.py`)**:
  - MT5 multi-timeframe DataFrame caching (`timeframe_dataframes` for H1, M15, M5).
  - Priority evaluation: institutional setups evaluated at top priority before legacy strategies (score 96.0).
  - Millimetric wick-based Stop Loss and swing-projected Take Profit (>= 2:1 RR).
- **Web API & Real-Time Visualization (`backend/controllers/web_server.py`, `frontend/src/`)**:
  - REST snapshot endpoints (`/api/market`, `/api/setups/active`) + WebSocket feed.
  - HTML5 Canvas 2D overlays in `frontend/src/components/Chart/CandleChart.tsx` (FVG bands, Volume Imbalance bands, 50% line, POC line + relative volume bar).
  - Live HUD setup status badges (`frontend/src/components/Chart/InstitutionalPanel.tsx`).
- **QA, Verification & Audit (`tests/`, Verification Gate)**:
  - Forensic Integrity Audit: CLEAN (0 mock stubs, 0 facades, authentic math).
  - Reviewers & Challengers: PASS. Production build compiled cleanly to `web/`.

## Feature Inventory
| # | Feature | Description | Milestone | Source | Status |
|---|---------|-------------|-----------|--------|--------|
| 1 | Setup 1: H1 Hammer / Long Wick | Detection of H1 long wick / pinbar with M5 sweep of previous swing, internal BOS, and FVG detection | M1 | R1 | DONE |
| 2 | Setup 2: H1 50% Equilibrium | H1 institutional expansion candle detection, 50% equilibrium level calculation, M5 touch + body close trigger, and invalidation | M1 | R2 | DONE |
| 3 | Setup 3: Fixed Range Volume Profile & POC | Accumulation of volume by price bin over active swing range, POC line detection, body close bounce trigger, and invalidation | M2 | R3 | DONE |
| 4 | Setup 4: M15 Volume Imbalance | Detection of consecutive M15 candles with non-overlapping bodies (body gap), boundary definition, retest trigger, and SL behind gap body | M2 | R4 | DONE |
| 5 | Setup Lifecycle State Machine | In-memory tracker managing states: "Esperando Retesteo", "Gatillo Confirmado", "Idea Muerta/Invalidada" | M3 | R1-R4, R5 | DONE |
| 6 | Trader Pipeline Integration | Multi-timeframe DataFrame caching in `AccountTrader`, priority signal dispatch in `_evaluate_signals`, millimetric SL/TP orders | M3 | R1-R4, Acceptance Criteria | DONE |
| 7 | Position Evaluator Invalidation | Dynamic invalidation handling and protective exit before catastrophic loss in `position_evaluator.py` | M3 | Acceptance Criteria | DONE |
| 8 | Web API & WebSocket Setup Snapshot | Expose active setup zones, lines, and states via REST endpoint (`/api/market` & `/api/setups/active`) and WebSocket | M3/M4 | R5, Acceptance Criteria | DONE |
| 9 | Frontend Canvas 2D Overlays | Render FVG bands, Volume Imbalance bands, 50% line, and POC line + relative volume profile bar on `CandleChart.tsx` | M4 | R5 | DONE |
| 10 | Frontend Setup Status HUD | Live badges displaying setup name and current status ("Esperando Retesteo", "Gatillo Confirmado", "Idea Muerta/Invalidada") | M4 | R5 | DONE |
| 11 | Direct Production Verification | Empirical mathematical tests, runtime assertions, and syntax/import verification | M5 | Acceptance Criteria | DONE |
| 12 | End-to-End System Verification | Comprehensive Verification Gate (2 Reviewers, 2 Challengers, Forensic Auditor) and production build | M5 | Acceptance Criteria | DONE |

## Milestones
| # | Name | Scope | Dependencies | Status |
|---|------|-------|-------------|--------|
| M1 | MÓDULO 1: Estructuras Price Action | Implement Setup 1 (H1 Hammer + M5 FVG) and Setup 2 (H1 50% Equilibrium) in `backend/signals/institutional_price_action.py` | none | DONE |
| M2 | MÓDULO 2: Volumen y Desbalances | Implement Setup 3 (Fixed Range Volume Profile & POC) and Setup 4 (M15 Volume Imbalance) in `backend/signals/institutional_volume.py` | none | DONE |
| M3 | MÓDULO 3: Integración de Ejecución y Pipeline | Implement lifecycle tracker, integrate MTF DataFrame cache, priority evaluation in `trader.py`, `position_evaluator.py`, and API endpoints in `web_server.py` | M1, M2 | DONE |
| M4 | MÓDULO 4: Frontend y Visualizador Web | Implement Canvas 2D overlays in `CandleChart.tsx`, setup status badges, API hooks, and verify `npm run build` | M1, M2 | DONE |
| M5 | MÓDULO 5: QA, Pruebas de Precisión y Auditoría | Direct production verification, Verification Gate (Reviewers, Challengers, Auditor), and production build | M1, M2, M3, M4 | DONE |

## Code Layout
- `backend/signals/institutional_price_action.py`: Setups 1 & 2 logic, level math, and triggers.
- `backend/signals/institutional_volume.py`: Setups 3 & 4 logic, Volume Profile, POC, Volume Imbalance.
- `backend/signals/institutional_tracker.py`: Setup lifecycle tracker, state machine, and data models.
- `backend/services/trader.py`: MTF cache and priority signal evaluation.
- `backend/services/position_evaluator.py`: Invalidation and SL/TP dynamic monitoring.
- `backend/controllers/web_server.py`: API endpoints for setup snapshots and WebSocket streaming.
- `frontend/src/types/market.types.ts`: TypeScript contracts for setups, FVG, Volume Imbalance, 50% line, POC.
- `frontend/src/components/Chart/CandleChart.tsx`: Canvas 2D rendering of setup overlays.
- `frontend/src/components/Chart/InstitutionalPanel.tsx`: Setup status panel / HUD.
- `web/`: Compiled production bundle (`index.html`, assets).
