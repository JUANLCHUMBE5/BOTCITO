# Handoff Report - Reviewer 1 (Backend & Trading Engine)

## Verdict
**REQUEST_CHANGES**

---

## 1. Observation

### Verification Command Execution
- Command executed:
  ```powershell
  .venv\Scripts\python.exe -c "import backend.signals.institutional_price_action, backend.signals.institutional_volume, backend.signals.institutional_tracker; print('REVIEWER 1 BACKEND OK')"
  ```
- Output:
  ```
  REVIEWER 1 BACKEND OK
  ```
- Exit code: `0`.

### Integrity Inspection
- Checked for hardcoded fixtures, dummy facade returns, or mock bypasses across:
  - `backend/signals/institutional_price_action.py`
  - `backend/signals/institutional_volume.py`
  - `backend/signals/institutional_tracker.py`
  - `backend/services/trader.py`
  - `backend/services/position_evaluator.py`
  - `backend/controllers/web_server.py`
- Result: **INTEGRITY PASS**. The code contains genuine, sophisticated algorithmic logic implementing Smart Money Concepts (SMC):
  - Setup 1: Genuine H1 hammer calculation (wick ratios, body ratios), sweep verification, M5 displacement BOS, and 3-candle FVG detection.
  - Setup 2: Genuine H1 expansion candle detection (>=1.75 ATR, body >=70%), exact 50% equilibrium level calculation `(high + low) / 2.0`.
  - Setup 3: Genuine Fixed Range Volume Profile (FRVP) discretizing range into price bins with proportional volume overlap calculation, POC detection, and Value Area (70%).
  - Setup 4: Genuine M15 body gap detection (`open_2 > close_1` or `open_2 < close_1`), active band definition, and retest trigger.
  - Risk Management: Wick-based Stop Loss and minimum 2:1 RR Take Profit enforced across all setups.
  - Engine Integration: `trader.py` integrates priority evaluation (score 96.0) before legacy strategies; `position_evaluator.py` monitors dynamic invalidations; `web_server.py` exposes `/api/setups/active` and `/api/market`.

### Adversarial Findings Observed During Stress-Testing

#### Observation A: `TypeError` on `pd.Timestamp` in `institutional_price_action.py`
- **Location**:
  - `backend/signals/institutional_price_action.py`:
    - Line 148: `t = float(candle.get("timestamp", candle.get("time", 0.0)))`
    - Line 156: `t = float(candle.get("timestamp", candle.get("time", 0.0)))`
    - Line 595: `timestamp = float(target_h1.get("timestamp", time.time()))`
    - Line 864: `timestamp = float(target_h1.get("timestamp", time.time()))`
- **Verbatim Error**:
  ```
  TypeError: float() argument must be a string or a real number, not 'Timestamp'
  ```
- **Observed Behavior in Live Pipeline**:
  `backend/signals/indicators.py` creates DataFrame timestamps as `pd.to_datetime(..., unit="ms", utc=True)`.
  When `df_h1` is passed from `trader.py:842` into `detect_price_action_setups`, `target_h1["timestamp"]` is a `pandas.Timestamp`.
  Calling `float(...)` raises `TypeError`. In `trader.py:847`, this is caught by `except Exception as exc: self.logger.debug("Error en scan price action: %s", exc)` and silently dropped.
  **Impact**: Setup 1 and Setup 2 fail silently on every tick and NEVER execute in live trading.

#### Observation B: Historical Candle Iteration in Setup 2 Causes Instant False Invalidation
- **Location**:
  - `backend/signals/institutional_price_action.py`, lines 900-907:
    ```python
    if df_m5 is not None and len(df_m5) > 0:
        for idx in range(len(df_m5)):
            candle_m5 = df_m5.iloc[idx]
            setup = update_setup_2_state(setup, candle_m5)
            if setup.state in (STATE_TRIGGER_CONFIRMED, STATE_INVALIDATED):
                break
    ```
- **Observed Behavior**:
  `df_m5` contains historical candles spanning several hours.
  Candle `df_m5.iloc[0]` occurred *before* the H1 institutional breakout candle was formed.
  Because the H1 candle was a bullish breakout to new highs, the prices prior to the breakout (at `idx = 0`) were traded below the 50% equilibrium level.
  When `update_setup_2_state` evaluates `df_m5.iloc[0]`, `close < level_50` is immediately true.
  The setup is instantly marked as `Idea Muerta/Invalidada` at index 0 and aborted.
  **Impact**: Setup 2 is guaranteed to be killed on its very first detection pass.

#### Observation C: Invalidation Resurrection / Setup Zombification
- **Location**:
  - `backend/signals/institutional_tracker.py`, lines 212-251 (`register_setup`), lines 690-701 (`_find_duplicate_setup_id`)
  - `backend/signals/institutional_volume.py`, lines 622, 824 (`setup_id` creation using `int(time.time())`)
- **Observed Behavior**:
  1. When a setup reaches `Idea Muerta/Invalidada`, its `is_active` property becomes `False`.
  2. In `_find_duplicate_setup_id`:
     ```python
     for existing_id, existing in self._setups.items():
         if not existing.is_active:
             continue
     ```
     Because inactive setups are skipped, `_find_duplicate_setup_id` returns `None`.
  3. In `register_setup`, line 248 executes:
     `self._setups[setup.setup_id] = setup`
     If the incoming setup has the same `setup_id`, it overwrites the invalidated setup back to `Esperando Retesteo`.
  4. In `institutional_volume.py`, Setup 3 generates:
     `setup_id = f"setup_3_poc_{direction}_{symbol.replace('/', '_')}_{int(time.time())}"`
     Every polling cycle (every 5s), `time.time()` changes, so a brand new setup ID is created. Because `_find_duplicate_setup_id` ignores inactive setups, an invalidated POC is immediately resurrected under a new setup ID as `Esperando Retesteo`.
  **Impact**: Violates acceptance criteria that invalidated setups abort the signal or remain dead.

---

## 2. Logic Chain

1. **Premise 1 (R1 & R2 Runtime)**: In `backend/services/trader.py`, `self.timeframe_dataframes` holds DataFrames constructed via `build_dataframe()`, which parses timestamps to `pd.Timestamp`.
2. **Step 1 -> Observation A**: Passing these DataFrames to `detect_setup_1_hammer_fvg` and `detect_setup_2_equilibrium_50` causes an immediate `TypeError: float() argument must be a string or a real number, not 'Timestamp'`.
3. **Step 2 -> Observation B**: Even if the timestamp issue is bypassed, `detect_setup_2_equilibrium_50` loops starting from `idx = 0` of historical M5 candles (candles that closed before the H1 breakout), triggering `close < level_50` and immediately invalidating Setup 2.
4. **Step 3 -> Observation C**: For Setups 3 and 4, `setup_id` incorporates `time.time()`, and `InstitutionalSetupTracker._find_duplicate_setup_id` ignores non-active setups. When an idea is invalidated ("Idea Muerta"), the subsequent detection cycle re-ingests the same pattern and resurrects it back to `Esperando Retesteo`.
5. **Conclusion**: While the core mathematical formulas, visual levels, web endpoints, and trading pipeline are excellently designed and structurally sound, these three critical runtime defects prevent the setups from operating reliably in production. Therefore, changes must be requested before final approval.

---

## 3. Caveats

- **No Caveats**: All backend production files were examined directly. The findings were reproduced with standalone executable test scripts in the project virtual environment.

---

## 4. Conclusion & Required Actions

### Verdict: REQUEST_CHANGES

### Required Fixes for Backend Engineers:

1. **Fix Timestamp Parsing (`backend/signals/institutional_price_action.py`)**:
   In `extract_candle_ohlc` (lines 148, 156), line 595, and line 864, safely extract unix timestamp from `pd.Timestamp` or float:
   ```python
   raw_ts = candle.get("timestamp", candle.get("time", time.time()))
   if hasattr(raw_ts, "timestamp"):
       t = float(raw_ts.timestamp())
   elif isinstance(raw_ts, (int, float)):
       t = float(raw_ts) / 1000.0 if float(raw_ts) > 1e11 else float(raw_ts)
   else:
       try:
           t = float(raw_ts)
       except (ValueError, TypeError):
           t = time.time()
   ```

2. **Fix Historical M5 Iteration in Setup 2 (`backend/signals/institutional_price_action.py`)**:
   In `detect_setup_2_equilibrium_50` (lines 900-907), do NOT evaluate `range(len(df_m5))` from index 0. Only evaluate the latest candle (`df_m5.iloc[-1]`, identical to Setup 1), and allow subsequent candles to be evaluated dynamically by `InstitutionalSetupTracker.update_with_candle()`:
   ```python
   # Evaluate against current M5 candle to determine initial state
   if df_m5 is not None and len(df_m5) > 0:
       curr_m5 = df_m5.iloc[-1]
       setup = update_setup_2_state(setup, curr_m5)
   ```

3. **Fix Invalidation Zombification & Deterministic Setup ID (`backend/signals/institutional_tracker.py` & `institutional_volume.py`)**:
   - In `backend/signals/institutional_volume.py`:
     Make `setup_id` deterministic instead of using `int(time.time())`:
     - Setup 3: Use `swing.start_idx` and `swing.end_idx` or `swing.start_time`:
       `setup_id = f"setup_3_poc_{direction}_{symbol.replace('/', '_')}_{swing.start_idx}_{swing.end_idx}"`
     - Setup 4: Use candle indices:
       `setup_id = f"setup_4_vi_{direction}_{symbol.replace('/', '_')}_{i}"`
   - In `backend/signals/institutional_tracker.py`:
     In `register_setup`, if a setup with the same `setup_id` or matching key level already exists in `STATE_INVALIDATED` or `STATE_EXPIRED`, preserve that state and do NOT overwrite it back to `STATE_WAITING_RETEST`.

---

## 5. Verification Method

To independently verify the fixes:

1. **Import Verification**:
   ```powershell
   .venv\Scripts\python.exe -c "import backend.signals.institutional_price_action, backend.signals.institutional_volume, backend.signals.institutional_tracker; print('REVIEWER 1 BACKEND OK')"
   ```
2. **Timestamp & Real DataFrame Test**:
   ```powershell
   .venv\Scripts\python.exe -c "
   import pandas as pd
   from backend.signals.indicators import build_dataframe, add_indicators
   from backend.signals.institutional_price_action import detect_price_action_setups

   raw_h1 = [[1700000000000 + i*3600000, 2.0, 2.05, 1.95, 2.0, 100] for i in range(20)]
   raw_h1[-1] = [1700000000000 + 19*3600000, 1.85, 2.20, 1.84, 2.18, 500]
   raw_m5 = [[1700000000000 + 19*3600000 + j*300000, 2.18, 2.20, 2.10, 2.15, 50] for j in range(5)]
   df_h1 = add_indicators(build_dataframe(raw_h1))
   df_m5 = add_indicators(build_dataframe(raw_m5))

   setups = detect_price_action_setups(df_h1, df_m5)
   print('Detected PA setups count:', len(setups))
   assert len(setups) >= 1
   assert setups[0].state != 'Idea Muerta/Invalidada'
   print('Verification passed!')
   "
   ```
3. **Invalidation Permanence Test**:
   Verify that calling `evaluate_incoming_setups` after `mark_invalidated` keeps the setup in `Idea Muerta/Invalidada` and does not resurrect it to `Esperando Retesteo`.
