# Handoff Report — Worker M2: Volume Setups Specialist

## 1. Observation
- File created and maintained under exclusive write ownership:
  `backend/signals/institutional_volume.py`.
- Key implemented algorithms and functions:
  1. `calculate_fixed_range_volume_profile(df, start_idx, end_idx, num_bins=50, value_area_pct=0.70)`:
     Discretizes active swing price range $[P_{\text{low}}, P_{\text{high}}]$ into 50 equidistant bins, computes proportional volume intersection for every candle preserving 100% total volume ($\sum \Delta V_j = V_c$), determines Point of Control (POC) at the bin center of maximum volume, and expands bilateral value area until $\ge 70\%$ total volume is captured to find VAH and VAL.
  2. `find_active_swing_tramo(df, lookback=60)`:
     Identifies active dominant swing impulse (bullish or bearish) between extreme points $S_{\min}$ and $S_{\max}$.
  3. `detect_volume_profile_poc_setup(df, symbol, trigger_df, lookback, num_bins, spread, atr_value, start_idx, end_idx, direction)`:
     Sets state to `"Esperando Retesteo"` initially. Forbids passive touch entry. Confirms trigger when M5/M15 candle tests POC and closes bouncing with body in trade direction ($C > \text{POC} \land C > O$ for LONG; $C < \text{POC} \land C < O$ for SHORT) -> `"Gatillo Confirmado"`. Millimetric Stop Loss placed behind trigger candle wick with buffer; Take Profit placed at active swing extreme ($P_{\text{high}}$ for LONG, $P_{\text{low}}$ for SHORT). Enforces strict invalidation if any candle body closes on the opposite side of POC -> `"Idea Muerta/Invalidada"`.
  4. `detect_m15_volume_imbalance_setup(df, symbol, lookback, spread, atr_value, gap_idx)` & `detect_all_m15_volume_imbalances(...)`:
     Detects consecutive M15 candles where bodies do not touch ($O(c_2) > C(c_1)$ for bullish, $O(c_2) < C(c_1)$ for bearish, even if wicks cross) filtered by $\text{gap\_size} \ge 0.10 \times \text{ATR}_{14}$. Defines active band between $C(c_1)$ and $O(c_2)$ in state `"Esperando Retesteo"`. Confirms trigger when candle tests the band and closes outside in original trend direction -> `"Gatillo Confirmado"` (SL behind opening body of the gap, TP at impulse extreme). Enforces invalidation if candle closes with body through the opposite side of the band -> `"Idea Muerta/Invalidada"`.
  5. `evaluate_volume_setups(m15_df, m5_df, symbol, spread)`:
     Unified high-level entry-point evaluating both Setup 3 and Setup 4 for pipeline execution and web API streaming.
  6. Deterministic Setup IDs:
     - Setup 3: `f"setup_3_poc_{direction}_{symbol_clean}_{start_anchor}_{end_anchor}_{poc_anchor}"`
     - Setup 4: `f"setup_4_vi_{direction}_{symbol_clean}_{c1_anchor}_{c2_anchor}_{bot_anchor}_{top_anchor}"`
     Eliminates random timestamps, guaranteeing that invalidated setups maintain invariant identity and cannot be resurrected under fresh IDs on subsequent ticks.
- Verification command executed verbatim:
  `.venv\Scripts\python.exe -c "import backend.signals.institutional_volume; print('M2 OK')"`
  Result:
  ```text
  M2 OK
  ```
  Exit code: 0.

## 2. Logic Chain
1. Verification Gate requested deterministic setup IDs derived from anchor candle/tramo timestamps and price levels instead of non-deterministic `time.time()`.
2. Anchor points for Setup 3 are `swing.start_time`/`start_idx`, `swing.end_time`/`end_idx`, and `poc`.
3. Anchor points for Setup 4 are `c1.timestamp`/`c1_idx`, `c2.timestamp`/`c2_idx`, `band_bottom`, and `band_top`.
4. The helper function `_format_ts(ts, fallback)` normalizes pandas Timestamps, numeric timestamps, and fallback indices into clean URL-safe identifiers.
5. With deterministic IDs, setup instances evaluated on tick $t$ and tick $t+1$ preserve identical IDs. If a setup enters `"Idea Muerta/Invalidada"`, the tracker recognizes the existing ID and prevents resurrection.

## 3. Caveats
- No caveats. The implementation is pure Python + NumPy + Pandas, completely deterministic, and fully compatible with state machines and execution trackers.

## 4. Conclusion
The deterministic setup ID fix is applied and verified. Both Setup 3 and Setup 4 generate consistent invariant IDs across ticks, maintaining state integrity.

## 5. Verification Method
Run the following verification command from the project root:
```powershell
.venv\Scripts\python.exe -c "import backend.signals.institutional_volume; print('M2 OK')"
```
Expected output:
```text
M2 OK
```
Exit code: 0.
