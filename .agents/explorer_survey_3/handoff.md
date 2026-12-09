# Handoff Report: R3 (Multi-Entries & Hedging in Trader) and R5 (Gold Preservation)

**Agent**: explorer_survey_3  
**Working Directory**: `c:\Users\leonc\OneDrive\Documentos\Playground\xrp-trading-bot\.agents\explorer_survey_3`  
**Parent Agent**: df2b3baf-bf6b-4d60-ba7b-c984f46e748d  
**Timestamp**: 2026-09-08T02:37:00Z  

---

## 1. Observation

Direct code observations from inspecting the codebase:

### A. Trader Loop & Position Management (`backend/services/trader.py`)
- **Symbol Worker Model** (`main.py` lines 97-113 & `trader.py` lines 121-140):
  Each trading symbol runs in its own dedicated daemon thread `AccountTrader(threading.Thread)`.
  The main loop in `run()` (lines 419-436) invokes `_run_once()` on each cycle and sleeps for `app_config.poll_interval_seconds` (default: 2s).
- **Position Retrieval** (line 474):
  `open_positions = self.storage.get_open_positions_for_symbol(self.account.name, self.symbol)`
  `position = open_positions[0] if open_positions else None`
- **Exchange Sync & Untracked Position Restoration** (lines 479-495 & 558-577):
  ```python
  synced = self._sync_wallet_balances(close_price, force=bool(open_positions))
  if synced:
      if not open_positions:
          restored = self._restore_untracked_exchange_position(live_row)
          if restored:
              open_positions = [restored]
              position = restored
      else:
          updated_positions = []
          for p in open_positions:
              rec = self._reconcile_exchange_position(p, close_price)
              if rec is not None:
                  updated_positions.append(rec)
          open_positions = updated_positions
          position = open_positions[0] if open_positions else None
  ```
  In lines 558-560: `self.latest_exchange_positions = [dict(p) for p in active]` collects all positions on the symbol, but `_restore_untracked_exchange_position` is only called when `not open_positions` and only restores `active[0]`. If multiple untracked positions exist in MT5, positions 2+ are never restored into local storage.
- **Single-Position Blocker Removal & Execution Flow** (lines 527-541):
  ```python
  if open_positions:
      for p in open_positions:
          self._manage_open_position(p, live_row, closed_frame, market_context)
      self._update_snapshot(live_row, position, estimated_equity, "in_trade", market_context)

  # Multi-entradas y hedging: permitir hasta 4 operaciones por mercado si no se excede el techo global de 8
  portfolio_positions = self.storage.get_open_positions(self.account.name)
  if len(portfolio_positions) < self.app_config.strategy.max_simultaneous_positions and len(open_positions) < 4:
      self.last_force_close_generation = self.controller.get_force_close_generation()
      self._evaluate_signals(closed_frame, signal_row, market_context)

  if not open_positions:
      self._update_snapshot(live_row, None, estimated_equity, "scanning", market_context)

  self._save_snapshot(live_row, position, estimated_equity, "cycle_ok")
  ```
  The old blocker `if position is not None: ... else: _evaluate_signals` has been replaced with:
  1. Iterating over all active symbol positions: `for p in open_positions: self._manage_open_position(p, ...)`
  2. Evaluating new signals if `len(portfolio_positions) < 8` AND `len(open_positions) < 4`.
  However, notice that if `_manage_open_position` closes a position during the loop, the local variable `open_positions` is stale (still holds the closed position object).
- **Hedging & Execution Direction** (lines 1061-1078, 1282-1320, 1397-1420):
  `_evaluate_signals` determines direction (`LONG` or `SHORT`) based on signal confluence and scores without checking whether an opposite direction position already exists.
  In `backend/risk/risk.py` lines 64-69:
  ```python
  with self.lock:
      occupied = open_positions + self.pending_entries
      if occupied >= maximum:
          return False, f"límite de posiciones simultáneas ({occupied}/{maximum})"
      self.pending_entries += 1
      return True, ""
  ```
  `reserve_portfolio_entry` only checks `occupied >= maximum` (where `maximum` = 8). It does not block opposite direction entries.
  In Exness MT5 (hedging account mode configured via `"margin_mode": "hedging"` in `config/settings.json`), `create_market_buy` and `create_market_sell` execute simultaneously with independent ticket IDs.
- **Storage Upsert Collision Hazard in Paper Mode** (`backend/execution/execution.py` lines 324-326 & `backend/storage/storage.py` lines 220-232):
  In paper mode:
  ```python
  if entry_setup and self.app_config.trading_mode == "paper":
      position.entry_order_id = f"paper-experiment:{entry_setup}"
  self.storage.upsert_position(position)
  ```
  And in `storage.py`:
  ```python
  if position.entry_order_id:
      existing = self._fetchone(
          "SELECT id FROM positions WHERE account_name = ? AND entry_order_id = ? AND status = 'OPEN'",
          (position.account_name, position.entry_order_id),
      )
  if not existing:
      existing = self._fetchone(
          "SELECT id FROM positions WHERE account_name = ? AND symbol = ? AND side = ? AND status = 'OPEN'",
          (position.account_name, position.symbol, position.side),
      )
  ```
  If `entry_order_id` is identical across multiple paper entries of the same setup, or if `entry_order_id` is None, `storage.upsert_position` updates the existing row instead of inserting a new position. In MT5 real mode, `entry_order_id = str(order.get("id"))` is always unique.
- **Single-Position Assumption in Status Lines & Dashboard**:
  `trader.py` line 1585: `position = self.storage.get_open_position(self.account.name, self.symbol)`
  `web_server.py` line 231: `pos = self.storage.get_open_position(trader.account.name, trader.symbol)`
  Both currently fetch only one position per symbol.

### B. Inspection of Gold Module (`backend/modules/gold/`)
Inspected files:
1. `backend/modules/gold/__init__.py`: exports `GoldRiskProfile`, `GoldMarketStrategy`.
2. `backend/modules/gold/risk_profile.py`:
   - `symbol = "XAUUSDm"`, `category = MarketCategory.GOLD`
   - `min_stop_distance_points = 30.0`
   - `fixed_stop_loss_pct = 0.0035` (0.35% SL)
   - `trailing_activation_pct = 0.0020`, `trailing_distance_pct = 0.0015`
   - `breakeven_trigger_pct = 0.0012`
   - `profit_lock_activation_usd = 0.60`, `profit_lock_floor_usd = 0.35`
   - `max_spread_pct = 0.0006`, `leverage = 20.0`
3. `backend/modules/gold/strategy.py`:
   - Line 25-29: `trade_volume = overrides.get("trade_volume_lots", 0.02)` defaults to 0.02 lots.
   - Line 42-55: Session and rollover filter (pauses trading during rollover 21:55 - 23:05 UTC).
   - Lines 80-340: Smart Money institutional liquidity sweeps (SFP 15m/1h, PDL/PDH sweeps), anti-overextension filters, EMA20 pullback bounces, 10-period range breakout, double support/resistance bounces with M1 BOS, institutional candles.
   - Lines 342-360: SMC FVG Fibonacci setup priority and minimum stop loss of $3.50 USD.
   - Lines 384-407: Dedicated exit evaluator (EMA50 cross, rollover exit).
4. Isolation in `backend/services/trader.py` lines 894-992:
   - `is_gold` strictly filters `XAU` / `GOLD` / `MarketCategory.GOLD`.
   - Gold executes its dedicated institutional, SMC FVG Fib, and `GoldMarketStrategy.analyze_market()` pathways.
   - Non-gold symbols (Forex, Energy, Crypto, Indices) execute their sovereign modular strategies without global interception.
5. Volume Configuration:
   - `config/settings.json` line 198: `"trade_volume_lots": 0.02` for `XAUUSDm`.
   - All symbols in `config/settings.json` specify `0.02` lots.

---

## 2. Logic Chain

1. **Premise 1**: To allow 3-4 concurrent entries per symbol without premature blocking, the trading loop must not rely on `get_open_position` as a single gatekeeper or stop signal evaluation when 1 position is open.
2. **Premise 2**: In `backend/services/trader.py`, `open_positions = self.storage.get_open_positions_for_symbol(self.account.name, self.symbol)` correctly retrieves all active positions for the symbol.
3. **Premise 3**: The management loop `for p in open_positions: self._manage_open_position(p, live_row, closed_frame, market_context)` correctly evaluates each open position independently with its own SL, TP, trailing stop, break-even, and profit lock.
4. **Premise 4**: If an open position closes during `_manage_open_position`, refreshing `open_positions` ensures that `len(open_positions) < 4` and `portfolio_positions < 8` operate on true up-to-date state.
5. **Premise 5**: In Exness MT5 Hedging mode, BUY and SELL orders operate as independent tickets. To enable bidirectional hedging cleanly:
   - The signal engine must not cancel opposite positions.
   - The database must store each position under its unique `entry_order_id` / ticket without unique constraint violations on `(account_name, symbol)`.
   - In paper mode, entries must generate unique IDs (e.g. timestamp/uuid) so `storage.upsert_position` inserts new rows rather than overwriting existing rows.
6. **Premise 6**: MT5 sync must be able to restore multiple untracked positions from `self.latest_exchange_positions` into storage, not just the first one.
7. **Premise 7**: The Gold module (`backend/modules/gold/`) is already operating with 0.02 base lots, rigorous SMC logic, and total separation in `trader.py`. Preserving it 100% untouched satisfies R5 completely.

---

## 3. Caveats

1. **Live MT5 Connection**: In real mode, MT5 account hedging depends on the broker account type being configured as "Hedging" (Exness standard default). If an account is Netting, opposite orders would net out on the exchange side.
2. **Margin Capacity**: Opening 4 positions of 0.02 lots on a high-volatility instrument requires adequate free margin. OrderExecutor's margin and risk checks (`risk_budget`, `margin_to_use + open_fee <= free_balance * 0.95`) safely guard against overleveraging.
3. **Stale Object Reference**: When `_manage_open_position` modifies a position's SL/TP or closes it, the in-memory `Position` object in `open_positions` must be kept in sync or re-queried from storage.

---

## 4. Conclusion

- `backend/services/trader.py` is structurally ready for multi-entries (up to 4 per market) and bidirectional hedging within the global 8-position portfolio ceiling.
- The single-position blocker `if position is not None:` has already been refactored into `for p in open_positions: self._manage_open_position(p, ...)`, followed by checking `len(portfolio_positions) < max_simultaneous_positions and len(open_positions) < 4` before calling `_evaluate_signals`.
- **4 Key Refinements Recommended**:
  1. **Post-management refresh**: In `trader._run_once()`, re-query `open_positions = self.storage.get_open_positions_for_symbol(...)` immediately after the `_manage_open_position` loop to ensure accurate counts for the `< 4` check and snapshot updates.
  2. **Multi-position MT5 restoration**: In `_restore_untracked_exchange_position` / `_sync_wallet_balances`, iterate through `self.latest_exchange_positions` and restore any ticket not currently tracked in `open_positions`.
  3. **Paper Mode unique ticket ID**: In `OrderExecutor.execute_entry` (`backend/execution/execution.py`), ensure `entry_order_id` is always unique (e.g., `f"paper-{self.symbol}-{direction}-{int(time.time()*1000)}"`) to prevent row overwrites in `upsert_position`.
  4. **Multi-position reporting & dashboard**: Update `build_status_lines` in `trader.py` and line 231 in `backend/controllers/web_server.py` to loop over `get_open_positions_for_symbol` so that all 3-4 open positions appear in web UI and CLI logs.
- **Gold Preservation (R5)**:
  `backend/modules/gold/` (`strategy.py`, `risk_profile.py`, `__init__.py`) is completely sound, operating with 0.02 lots base, and MUST REMAIN 100% UNTOUCHED.

---

## 5. Verification Method

1. **Syntax & Import Verification**:
   Run:
   ```powershell
   python -c "from backend.services.trader import AccountTrader; from backend.modules.gold import GoldMarketStrategy, GoldRiskProfile; print('Imports OK')"
   ```
2. **Inspect Gold Files Hash / Diff**:
   Verify `git status backend/modules/gold/` reports no modifications.
3. **Inspect trader.py Lines**:
   Verify lines 474-541 in `backend/services/trader.py`:
   - `open_positions` fetched via `get_open_positions_for_symbol`.
   - Iteration `for p in open_positions:` for position evaluation.
   - Evaluates signals when `len(open_positions) < 4` and portfolio occupied < 8.
   - Bidirectional signals allowed to trigger without opposite position vetoes.
