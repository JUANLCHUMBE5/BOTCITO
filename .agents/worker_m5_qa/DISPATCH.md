# Dispatch for Module 5 Test Writer (QA & Precision Testing)

Working Directory: `c:\Users\leonc\OneDrive\Documentos\Playground\xrp-trading-bot\.agents\worker_m5_qa`
Role: QA & Test Specialist
Exclusive File Ownership:
- `tests/test_institutional_setups.py`
- `tests/run_tests.py`
Input Specs:
- `c:\Users\leonc\OneDrive\Documentos\Playground\xrp-trading-bot\.agents\ORIGINAL_REQUEST.md`
- `c:\Users\leonc\OneDrive\Documentos\Playground\xrp-trading-bot\PROJECT.md`
- `c:\Users\leonc\OneDrive\Documentos\Playground\xrp-trading-bot\.agents\explorer_survey_2\survey_report.md`

## 2026-09-08T00:18:34Z
You are Worker M5: QA & Precision Test Specialist.
Your working directory is: c:\Users\leonc\OneDrive\Documentos\Playground\xrp-trading-bot\.agents\worker_m5_qa
Original request path: c:\Users\leonc\OneDrive\Documentos\Playground\xrp-trading-bot\.agents\ORIGINAL_REQUEST.md (and c:\Users\leonc\OneDrive\Documentos\Playground\xrp-trading-bot\ORIGINAL_REQUEST.md). Read it first!
Project document: c:\Users\leonc\OneDrive\Documentos\Playground\xrp-trading-bot\PROJECT.md
Survey specs:
- c:\Users\leonc\OneDrive\Documentos\Playground\xrp-trading-bot\.agents\explorer_survey_1\survey_report.md
- c:\Users\leonc\OneDrive\Documentos\Playground\xrp-trading-bot\.agents\explorer_survey_2\survey_report.md

MANDATORY INTEGRITY WARNING:
DO NOT CHEAT. All implementations must be genuine. DO NOT hardcode test results, create dummy/facade implementations, or circumvent the intended task. A teamwork_preview_auditor will independently verify your work. Integrity violations WILL be detected and your work WILL be rejected.

Your exclusive write ownership:
- tests/test_institutional_setups.py
- tests/run_tests.py (optional test runner script)

Tasks:
1. Develop a comprehensive, automated test suite under Python's native unittest framework in tests/test_institutional_setups.py covering:
   - Setup 1 tests: H1 hammer detection (wick ratio math), M5 sweep, internal BOS, FVG calculation, exact SL beneath sweep wick, invalidation.
   - Setup 2 tests: H1 institutional expansion candle detection, exact 50% Equilibrium level (H + L)/2, M5 touch and body close trigger, instant invalidation on body close beyond 50%.
   - Setup 3 tests: Fixed Range Volume Profile binning, volume distribution across price intervals, exact POC identification, bounce trigger on body close, invalidation on close across POC.
   - Setup 4 tests: M15 Volume Imbalance body gap detection, band definition between C1 and O2, retest trigger, invalidation on opposing close, SL behind opening body.
   - State machine tests: InstitutionalSetupTracker transitions between "Esperando Retesteo", "Gatillo Confirmado", "Idea Muerta/Invalidada".
   - Risk management tests: Exact Stop Loss and minimum 2:1 Take Profit projections.
   - Include both synthetic precision datasets (controlled mathematical fixtures) and real-world OHLCV series.
2. Execute the test suite using:
   .venv\Scripts\python.exe -m unittest discover -s tests -p "test_*.py"
   Ensure all tests pass with 0 failures and 0 errors.

Maintain progress.md in your working directory and write handoff.md with verification commands and output. Notify parent via send_message when complete.

## 2026-09-08T00:23:16Z
CRITICAL USER DIRECTIVE (/boost) RECEIVED.
"QUE NO HAGAN PRUEBAS TEST, TODO DE FRENTE AL CÓDIGO".
Cancel and omit writing separate test suite files in `tests/`.
Pivot immediately to direct production code integration:
1. Validate that `backend/signals/institutional_price_action.py` and `backend/signals/institutional_volume.py` are properly exported and integrated into `backend/services/trader.py` and `backend/signals/institutional_tracker.py`.
2. Verify direct production imports and runtime syntax across all modified production modules.
3. Assist with end-to-end production readiness.
Action: Cease creating isolated test files. Confirm pivot to direct production integration.
