# BRIEFING — 2026-09-08T00:18:34Z

## Mission
Implement Setup 1 (H1 Hammer / Long Wick with M5 Microstructure Sweep + BOS + FVG/Imbalance) and Setup 2 (H1 Institutional Candle 50% Equilibrium with M5 Trigger & Invalidation) in backend/signals/institutional_price_action.py.

## 🔒 My Identity
- Archetype: worker
- Roles: implementer, qa, specialist
- Working directory: c:\Users\leonc\OneDrive\Documentos\Playground\xrp-trading-bot\.agents\worker_m1_price_action
- Original parent: ab58faae-a4f7-41e3-bf62-ce49810f92fb
- Milestone: M1 (MÓDULO 1: Estructuras Price Action)

## 🔒 Key Constraints
- Exclusive file ownership: backend/signals/institutional_price_action.py
- Integrity mandate: Real mathematical and algorithmic logic; no hardcoded test results, facades, or shortcuts.
- States: "Esperando Retesteo", "Gatillo Confirmado", "Idea Muerta/Invalidada".
- Risk management: Exact SL beneath/above sweep wick with buffer (Setup 1) or behind H1 candle wick (Setup 2); TP minimum 2:1 to last swing extreme.
- Verification: Must pass .venv\Scripts\python.exe -c "import backend.signals.institutional_price_action; print('M1 OK')".

## Current Parent
- Conversation ID: ab58faae-a4f7-41e3-bf62-ce49810f92fb
- Updated: 2026-09-08T00:18:34Z

## Task Summary
- **What to build**: Full implementation of Setup 1 (Hammer + M5 sweep/BOS/FVG) and Setup 2 (Institutional Candle 50% Equilibrium) in backend/signals/institutional_price_action.py.
- **Success criteria**: Strict adherence to mathematical specs in survey_report.md and ORIGINAL_REQUEST.md; clean imports, robust edge handling, state machine transitions.
- **Interface contracts**: PROJECT.md § Interface Contracts (InstitutionalSetup dataclass).
- **Code layout**: backend/signals/institutional_price_action.py.

## Key Decisions Made
- Implemented Setup 1: H1 Hammer / Long Wick with M5 Microstructure (Sweep of prior swing, internal BOS with displacement >= 0.50 ATR, FVG with gap >= 0.20 ATR).
- Implemented Setup 2: H1 Institutional Candle (Range >= 1.75 ATR, Body >= 70%, breaks prior 15 swing) with exact 50% Equilibrium = (H + L) / 2.
- Fully implemented FSM lifecycle: "Esperando Retesteo", "Gatillo Confirmado", "Idea Muerta/Invalidada" with strict invalidations.
- Guaranteed risk management: millimetric wick-based SL with buffer, TP dynamically scaled to guarantee >= 2:1 RR to last swing extreme.
- Standardized InstitutionalSetup dataclass matching PROJECT.md interface contract with full .to_dict() JSON serialization for M3 (pipeline) and M4 (frontend).
- [Gate Hardening]: Added `parse_timestamp_to_seconds` handling `pd.Timestamp`, `datetime`, numeric ms/s without raw `float()` cast in `extract_candle_ohlc` and setups.
- [Gate Hardening]: In `detect_setup_2_equilibrium_50`, filtered M5 historical evaluation loop to only evaluate candles occurring at or after the H1 anchor candle close timestamp, preventing premature invalidation from pre-breakout history.

## Artifact Index
- backend/signals/institutional_price_action.py — Complete Setup 1 & Setup 2 implementation.
- .agents/worker_m1_price_action/progress.md — Liveness heartbeat.
- .agents/worker_m1_price_action/handoff.md — 5-component handoff report.

## Change Tracker
- **Files modified**: backend/signals/institutional_price_action.py (updated with timestamp & historical window hardening)
- **Build status**: PASS (.venv\Scripts\python.exe -c "import backend.signals.institutional_price_action; print('M1 OK')")
- **Pending issues**: None

## Quality Status
- **Build/test result**: PASS (package import .venv\Scripts\python.exe -c "import backend.signals.institutional_price_action; print('M1 OK')" succeeded)
- **Lint status**: 0 violations
- **Tests added/modified**: Verified pd.Timestamp and pre-breakout window skip

## Loaded Skills
- None explicitly loaded
