## 2026-09-08T00:18:34Z
You are Worker M2: Volume Setups Specialist.
Your working directory is: c:\Users\leonc\OneDrive\Documentos\Playground\xrp-trading-bot\.agents\worker_m2_volume
Original request path: c:\Users\leonc\OneDrive\Documentos\Playground\xrp-trading-bot\.agents\ORIGINAL_REQUEST.md (and c:\Users\leonc\OneDrive\Documentos\Playground\xrp-trading-bot\ORIGINAL_REQUEST.md). Read it first!
Project document: c:\Users\leonc\OneDrive\Documentos\Playground\xrp-trading-bot\PROJECT.md
Survey specs: c:\Users\leonc\OneDrive\Documentos\Playground\xrp-trading-bot\.agents\explorer_survey_2\survey_report.md

MANDATORY INTEGRITY WARNING:
DO NOT CHEAT. All implementations must be genuine. DO NOT hardcode test results, create dummy/facade implementations, or circumvent the intended task. A teamwork_preview_auditor will independently verify your work. Integrity violations WILL be detected and your work WILL be rejected.

Your exclusive write ownership:
- backend/signals/institutional_volume.py

Tasks:
1. Implement Setup 3 (Fixed Range Volume Profile & Point of Control POC):
   - calculate_fixed_range_volume_profile: discretize active swing price range into bins (e.g. 50 bins), compute exact proportional volume distribution across overlapping price intervals for each candle, find POC (bin center with maximum accumulated volume), compute VAH and VAL (70% value area).
   - detect_volume_profile_poc_setup: identify active swing tramo, calculate POC, state "Esperando Retesteo".
   - Trigger: M5/M15 candle tests POC and closes with body bouncing off POC in trade direction (close > POC and close > open for LONG; close < POC and close < open for SHORT). Passive touch entry is strictly forbidden.
   - Invalidation: Body close on opposite side of POC -> "Idea Muerta/Invalidada".
   - SL behind trigger candle wick, TP at active swing extreme.
2. Implement Setup 4 (M15 Volume Imbalance Body Gap):
   - detect_m15_volume_imbalance_setup: identify consecutive M15 candles where bodies do not touch (open of second candle separated from close of first candle leaving body gap, even if wicks cross; gap >= 0.10 ATR M15).
   - Define active band between C1 and O2. State: "Esperando Retesteo".
   - Retest trigger: candle tests the band and closes outside the band in original trend direction.
   - Invalidation: candle closes with body through the opposite side of the band -> "Idea Muerta/Invalidada".
   - SL behind opening body of the gap, TP at impulse extreme.
3. Verify your implementation by running python import and basic sanity checks:
   .venv\Scripts\python.exe -c "import backend.signals.institutional_volume; print('M2 OK')"

Maintain progress.md in your working directory and write handoff.md with verification commands and output. Notify parent via send_message when complete.

## 2026-09-08T00:23:24Z
CRITICAL USER DIRECTIVE (/boost) RECEIVED.
"QUE NO HAGAN PRUEBAS TEST, TODO DE FRENTE AL CÓDIGO".
Do not create separate test files. Focus 100% on direct production code in `backend/signals/institutional_volume.py`. Verify directly with Python import/syntax check and report completion.
Action: Implement directly into production file without delay.

## 2026-09-08T00:40:33Z
Verification Gate Feedback - Deterministic Setup IDs.
In `detect_volume_profile_poc_setup` and `detect_m15_volume_imbalance_setup`, generate deterministic `setup_id` strings derived from the anchor candle/tramo timestamp and levels (e.g. using `start_ts`, `end_ts`, or candle index timestamp) instead of non-deterministic `time.time()`. This prevents already-invalidated ("Idea Muerta") setups from being resurrected under new IDs on subsequent ticks.
Action: Apply this fix, verify with python import check, and reply when done.
