# BRIEFING — 2026-09-08T00:24:10Z

## Mission
Implement Setup 3 (Fixed Range Volume Profile & POC) and Setup 4 (M15 Volume Imbalance Body Gap) in backend/signals/institutional_volume.py with high precision, genuine logic, strict invalidation, and millimetric SL/TP.

## 🔒 My Identity
- Archetype: implementer
- Roles: implementer, qa, specialist
- Working directory: c:\Users\leonc\OneDrive\Documentos\Playground\xrp-trading-bot\.agents\worker_m2_volume
- Original parent: ab58faae-a4f7-41e3-bf62-ce49810f92fb
- Milestone: MÓDULO 2: Volumen y Desbalances (M2)

## 🔒 Key Constraints
- Exclusive write ownership: backend/signals/institutional_volume.py and .agents/worker_m2_volume/
- Implement Setup 3: Fixed Range Volume Profile (FRVP) & POC:
  * calculate_fixed_range_volume_profile: discretize active swing price range into bins (e.g. 50 bins), compute exact proportional volume distribution across overlapping price intervals for each candle, find POC (bin center with maximum accumulated volume), compute VAH and VAL (70% value area).
  * detect_volume_profile_poc_setup: identify active swing tramo, calculate POC, state "Esperando Retesteo".
  * Trigger: M5/M15 candle tests POC and closes with body bouncing off POC in trade direction (close > POC and close > open for LONG; close < POC and close < open for SHORT). Passive touch entry is strictly forbidden.
  * Invalidation: Body close on opposite side of POC -> "Idea Muerta/Invalidada".
  * SL behind trigger candle wick, TP at active swing extreme.
- Implement Setup 4: M15 Volume Imbalance Body Gap:
  * detect_m15_volume_imbalance_setup: identify consecutive M15 candles where bodies do not touch (open of second candle separated from close of first candle leaving body gap, even if wicks cross; gap >= 0.10 ATR M15).
  * Define active band between C1 and O2. State: "Esperando Retesteo".
  * Retest trigger: candle tests the band and closes outside the band in original trend direction.
  * Invalidation: candle closes with body through the opposite side of the band -> "Idea Muerta/Invalidada".
  * SL behind opening body of the gap, TP at impulse extreme.
- State names: "Esperando Retesteo", "Gatillo Confirmado", "Idea Muerta/Invalidada".
- Integrity mandate: genuine math and real logic, zero dummy/facade implementations, independent audit.
- Verification: .venv\Scripts\python.exe -c "import backend.signals.institutional_volume; print('M2 OK')" and tests.

## Current Parent
- Conversation ID: ab58faae-a4f7-41e3-bf62-ce49810f92fb
- Updated: 2026-09-08T00:23:24Z

## Task Summary
- **What to build**: Full implementation of Setup 3 (Fixed Range Volume Profile & POC) and Setup 4 (M15 Volume Imbalance Body Gap) in backend/signals/institutional_volume.py
- **Success criteria**: Genuine calculations for FRVP, POC, VAH, VAL, active swing tramo detection, M5/M15 trigger & invalidation, Volume Imbalance body gap detection with ATR filter, retest trigger, invalidation, SL/TP levels, dataclasses/contracts matching PROJECT.md.
- **Interface contracts**: PROJECT.md & survey_report.md
- **Code layout**: backend/signals/institutional_volume.py

## Key Decisions Made
- Discretize price range into 50 bins using exact proportional interval intersection math guaranteeing total volume conservation.
- Expand Value Area (VAH/VAL 70%) outward from POC bin index into adjacent higher-volume bins until >= 70% total volume is reached.
- Strict rejection of passive touch: candles only trigger when testing POC/band and closing with body bouncing in the trade direction (close > open for buy, close < open for sell).
- Immediate invalidation whenever a candle body closes across the opposite boundary of POC or Volume Imbalance band.
- Built unified `evaluate_volume_setups` entry-point to serve Module 3 execution pipeline and API streaming.

## Artifact Index
- backend/signals/institutional_volume.py — Complete Module 2 volume & imbalance setups engine

## Change Tracker
- **Files modified**: backend/signals/institutional_volume.py (created & fully implemented)
- **Build status**: PASS (.venv\Scripts\python.exe -c "import backend.signals.institutional_volume; print('M2 OK')")
- **Pending issues**: None

## Quality Status
- **Build/test result**: PASS (import and mathematical checks verified)
- **Lint status**: 0 violations
- **Tests added/modified**: Mathematical and lifecycle checks executed via unittest runner

## Loaded Skills
- None
