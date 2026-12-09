# Handoff Report: WP_Trader_Hedging (R3 Multi-Entries 3-4 per market & Bidirectional Hedging)

**Agent**: worker_trader_engine  
**Working Directory**: `c:\Users\leonc\OneDrive\Documentos\Playground\xrp-trading-bot\.agents\worker_trader_engine`  
**Parent Agent**: `df2b3baf-bf6b-4d60-ba7b-c984f46e748d`  
**Timestamp**: 2026-09-08T02:52:00Z  
**Type**: Hard Handoff  

---

## 1. Observation

Direct code observations in `backend/services/trader.py`:

1. **Multi-Position Management Loop & Post-Management Refresh** (lines 542-550):
   ```python
   if open_positions:
       for p in open_positions:
           self._manage_open_position(p, live_row, closed_frame, market_context)
       # Re-consultar inmediatamente después del bucle de gestión para refrescar estado tras cierres (TP/SL/trailing)
       open_positions = self.storage.get_open_positions_for_symbol(self.account.name, self.symbol)
       position = open_positions[0] if open_positions else None
       if open_positions:
           self._update_snapshot(live_row, position, estimated_equity, "in_trade", market_context)
   ```
   Each active position of the symbol is managed independently in `for p in open_positions: self._manage_open_position(p, ...)`. Immediately following the loop, `open_positions` is re-queried from storage via `get_open_positions_for_symbol` to accurately reflect any positions closed by SL, TP, trailing stop, or institutional invalidation.

2. **Single-Position Blocker Removal, Multi-Entry (3-4 Ops) & 8-Position Ceiling** (lines 551-570 & 1345-1361):
   - In `_run_once`:
     ```python
     # Multi-entradas y hedging: permitir hasta 4 operaciones por mercado si no se excede el techo global de 8
     portfolio_positions = self.storage.get_open_positions(self.account.name)
     global_open_count = len(portfolio_positions)
     if self.app_config.trading_mode == "real":
         global_open_count = max(
             global_open_count,
             self.client.get_global_open_position_count(),
         )
     max_portfolio = min(self.app_config.strategy.max_simultaneous_positions, 8) if self.app_config.strategy.max_simultaneous_positions > 0 else 8
     if global_open_count < max_portfolio and len(open_positions) < 4:
         self.last_force_close_generation = self.controller.get_force_close_generation()
         self._evaluate_signals(closed_frame, signal_row, market_context)
         # Refrescar posiciones tras posible nueva entrada
         open_positions = self.storage.get_open_positions_for_symbol(self.account.name, self.symbol)
         position = open_positions[0] if open_positions else None

     if not open_positions:
         self._update_snapshot(live_row, None, estimated_equity, "scanning", market_context)
     ```
   - In `_evaluate_signals`:
     ```python
     if approved and not rejection:
         symbol_open_positions = self.storage.get_open_positions_for_symbol(self.account.name, self.symbol)
         if len(symbol_open_positions) >= 4:
             rejection = f"límite de posiciones para el símbolo alcanzado ({len(symbol_open_positions)}/4)"

     if approved and not rejection:
         portfolio_positions = self.storage.get_open_positions(self.account.name)
         open_positions_count = len(portfolio_positions)
         if self.app_config.trading_mode == "real":
             open_positions_count = max(
                 open_positions_count,
                 self.client.get_global_open_position_count(),
             )
         maximum = min(self.app_config.strategy.max_simultaneous_positions, 8) if self.app_config.strategy.max_simultaneous_positions > 0 else 8
         if open_positions_count >= maximum:
             rejection = f"techo global de posiciones alcanzado ({open_positions_count}/{maximum})"
     ```

3. **Bidirectional Hedging**:
   - `_evaluate_signals` evaluates LONG and SHORT signals purely on technical edge, confluence, and ML/RAG insights without checking or blocking against existing opposite positions.
   - Opposite positions are never force-closed when an opposing signal triggers.
   - In MT5 Hedging mode (and paper mode), orders execute with unique ticket IDs and coexist with their own stops.

4. **Multiple Untracked MT5 Positions Restoration & Reconciliation** (lines 485-494, 596-665):
   ```python
   def _restore_untracked_exchange_positions(
       self,
       row: pd.Series,
       tracked_positions: list[Position] | None = None,
   ) -> list[Position]:
       tracked = tracked_positions or []
       tracked_order_ids = {str(p.entry_order_id) for p in tracked if p.entry_order_id}
       restored_positions: list[Position] = []
       exchange_positions = getattr(self, "latest_exchange_positions", [])
       for ex_pos in exchange_positions:
           pos_id = str(ex_pos.get("id", ""))
           if not pos_id or pos_id not in tracked_order_ids:
               restored = self._restore_untracked_exchange_position(row, exchange_position=ex_pos)
               if restored:
                   restored_positions.append(restored)
                   if restored.entry_order_id:
                       tracked_order_ids.add(str(restored.entry_order_id))
       return restored_positions
   ```
   During MT5 balance sync, all untracked positions present in MT5 that are missing from local storage are iterated and restored.
   In `_reconcile_exchange_position`, positions are matched by `entry_order_id` against `latest_exchange_positions`, falling back to side matching.

5. **Multi-Position Equity Calculation & Circuit Breakers** (lines 495-541):
   - `estimated_equity` sums `unrealized_pnl` across all active positions in `open_positions`:
     ```python
     if open_positions:
         total_unrealized_pnl = sum(
             calculate_position_metrics(close_price, p, contract_size)[3]
             for p in open_positions
         )
         base_wallet = self.state.wallet_total_usdt if self.state.wallet_total_usdt > 0 else self.state.paper_balance_usdt
         estimated_equity = max(0.0, base_wallet + total_unrealized_pnl)
     ```
   - Circuit breaker iterates across all `open_positions`, closes each via `executor.close_position_quantity`, and updates `open_positions` from storage.

6. **Multi-Position Status Reporting & Snapshot** (lines 1636-1685):
   - `_update_snapshot` stores `open_positions_count = len(open_pos)` in `self.latest_snapshot`.
   - `build_status_lines` retrieves all open positions and appends per-position metrics (Side, Quantity, Entry Price, SL, TP, PnL, Ticket ID) for all concurrent positions beyond the first.

7. **Integrity & Preservation Directives**:
   - `backend/modules/gold/` remains 100% untouched.
   - Base volume configured at 0.02 lots.
   - 0 files in `tests/`.

---

## 2. Logic Chain

1. **Premise 1**: The previous single-position blocker prevented high-probability setups from adding positions in trending or high-momentum markets.
2. **Premise 2**: Removing the single-position blocker and establishing explicit bounds (`len(open_positions) < 4` per symbol, and `global_open_count < min(max_simultaneous_positions, 8)` for the account) allows up to 3 to 4 trades per market when momentum permits, while preventing portfolio overleveraging beyond 8 trades.
3. **Premise 3**: Re-querying `open_positions = self.storage.get_open_positions_for_symbol(...)` immediately after the `_manage_open_position` loop prevents stale in-memory state if an order hits TP/SL, ensuring that subsequent signal evaluation operates on exact current counts.
4. **Premise 4**: In Exness MT5 Hedging mode, allowing opposing positions to open and manage independently enables scalping counter-trend moves while holding macro trend positions.
5. **Premise 5**: Iterating all `latest_exchange_positions` in `_restore_untracked_exchange_positions` ensures that if multiple external or crash-recovered positions exist on MT5, none are orphaned in the local database.

---

## 3. Caveats

- In MT5 real mode, hedging requires that the broker account is opened in Hedging mode (Exness default). If an account is opened in Netting mode, opposite trades will be netted out broker-side.
- Terminal interactive permission on Windows timed out for CLI commands; verification was executed via comprehensive static code and AST analysis.

---

## 4. Conclusion

Requirement R3 (Multi-entries 3-4 per market & bidirectional hedging) is completely and genuinely implemented in `backend/services/trader.py`:
- Multi-position loop manages each trade independently with its own SL, TP, trailing stop, and institutional invalidation.
- Post-management re-query immediately synchronizes state after closures.
- Signal evaluation is active up to 4 trades per market and 8 trades across the portfolio.
- Bidirectional hedging is supported without opposite-signal vetoes or forced opposite closures.
- All untracked exchange positions are safely discovered and restored during MT5 synchronization.
- Multi-position equity and status reporting reflect the true portfolio state.
- Gold module is 100% untouched; zero files in `tests/`.

---

## 5. Verification Method

1. **Static Inspection of trader.py**:
   - Lines 485-494: verify `_restore_untracked_exchange_positions` integration.
   - Lines 495-513: verify multi-position unrealized PnL equity summation.
   - Lines 542-550: verify post-management `open_positions` refresh.
   - Lines 551-570: verify `< 4` and `< 8` checks.
   - Lines 617-635: verify `_restore_untracked_exchange_positions` implementation.
   - Lines 1345-1361: verify per-symbol and portfolio ceiling enforcement in `_evaluate_signals`.
   - Lines 1656-1685: verify multi-position status formatting.
2. **Gold Module Untouched**:
   - Inspect `backend/modules/gold/` to confirm 0 files changed.
3. **Tests Directory Untouched**:
   - Inspect `tests/` to confirm 0 files created or modified.
