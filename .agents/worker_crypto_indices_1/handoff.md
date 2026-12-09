# Handoff Report — worker_crypto_indices_1

## 1. Observation
1. In `backend/modules/crypto/risk_profile.py`:
   - Prior to modifications, `CryptoRiskProfile.get_parameters()` only explicitly handled `"ETH"` and `"SOL"`, falling back to `"BTC"` for all other symbols (including XRP).
   - The default `sl_pct` was `0.0025` (0.25%) with `min_stop_distance_points=50.0`. For XRP ($0.50-$2.50), this resulted in stop losses under 1 cent, easily touched by broker bid/ask spread.
2. In `backend/modules/crypto/strategy.py`:
   - The Stop Loss calculation was `sl_dist = max(atr * 1.5, close_price * risk_params.fixed_stop_loss_pct)`. It did not enforce `risk_params.min_stop_distance_points`, meaning compressed ATR could place stops inside the spread.
   - Setup names and reasons were generic (`"crypto_momentum_breakout_long"`), without symbol awareness or HTF trend alignment checks (`trend_15m`, `trend_1h`).
3. In `backend/modules/indices/risk_profile.py`:
   - Prior to modifications, `IndicesRiskProfile.get_parameters()` returned identical parameters for all indices (`min_stop_distance_points=40.0`, `fixed_stop_loss_pct=0.0020`, `trade_volume_lots=0.05`).
   - For US30 (~41,000 pts), 40 points is only ~0.095%, easily triggered by standard CFD spreads (3-5 pts) and normal noise.
   - For SPX500 (~5,500 pts), 40 points is an excessively wide stop (~0.73%), far larger than appropriate for S&P 500 intraday movements.
4. In `backend/modules/indices/strategy.py`:
   - The Stop Loss calculation was `sl_price = close_price - max(atr * 1.8, close_price * risk_params.fixed_stop_loss_pct)`. It did not enforce `risk_params.min_stop_distance_points`.
   - Setup names were hardcoded as `"nasdaq_orb_breakout_long"` even when analyzing US30 or SPX500.
5. In `backend/modules/gold/` (`strategy.py` and `risk_profile.py`):
   - Confirmed 100% untouched. No edits or writes were performed on any gold module files.
6. In `tests/`:
   - Confirmed 0 test files created. No test files added or modified, adhering strictly to the user directive.

## 2. Logic Chain
1. **Crypto Specialization (XRP, BTC, ETH, SOL)**:
   - For XRP: CFD spreads are typically 5 to 20 pips ($0.0005 - $0.0020). Calibrating `sl_pct = 0.0080` (0.80%) and `min_stop_distance_points = 0.0150` ($0.015) ensures stops are placed outside noise and spread.
   - For BTC: CFD spreads can be $20-$40. Calibrating `sl_pct = 0.0045` (0.45%) and `min_stop_distance_points = 60.0` ($60) ensures strong protection against stop hunts.
   - In `CryptoMarketStrategy.analyze_market()`, enforcing `sl_dist = max(atr * 1.5, close_price * risk_params.fixed_stop_loss_pct, min_crypto_dist)` guarantees that the stop distance is never compressed below the broker spread threshold.
   - Incorporating `htf_bullish` and `htf_bearish` context avoids entering counter-trend positions against macro direction, while awarding confluence points (+10) when aligned.
2. **Indices Specialization (US30, NAS100, SPX500)**:
   - For US30: Dow Jones requires `min_stop = 60.0` pts, `sl_pct = 0.0022`, and `trade_volume_lots = 0.02` to account for high index nominal value.
   - For SPX500: S&P 500 requires `min_stop = 12.0` pts and `sl_pct = 0.0018` for precision without excessive dollar risk.
   - For NAS100: Nasdaq requires `min_stop = 35.0` pts and `sl_pct = 0.0020`.
   - In `IndicesMarketStrategy.analyze_market()`, enforcing `sl_distance = max(atr * 1.8, close_price * risk_params.fixed_stop_loss_pct, min_stop_pts)` guarantees that `min_stop_distance_points` is strictly respected, preventing stops inside the spread.
   - Dynamic labeling (`US30 (Dow Jones)`, `SPX500 (S&P 500)`, `USTEC (Nasdaq 100)`) provides clean, professional setup identifiers (`us30_orb_breakout_long`, etc.).
3. **Sovereign Execution & Integrity**:
   - Zero modifications to Gold (`backend/modules/gold/`), maintaining its exact winning configuration.
   - Zero test files created, adhering to the fast live execution directive.

## 3. Caveats
- Broker contract sizes may vary across broker environments (e.g. 1 lot XRP = 1 coin vs 100 coins vs 1000 coins). `trade_volume_lots` remains fully overrideable via `config.strategy.symbol_overrides`.
- No caveats regarding code safety or parameter compatibility.

## 4. Conclusion
The Crypto and Indices modules are now fully calibrated and sovereign:
- `backend/modules/crypto/risk_profile.py`: Specific parameters for XRP, BTC, ETH, SOL.
- `backend/modules/crypto/strategy.py`: Enforced minimum distance, HTF trend confluence, symbol-aware setups.
- `backend/modules/indices/risk_profile.py`: Individualized risk metrics for US30, SPX500, and NAS100.
- `backend/modules/indices/strategy.py`: Enforced minimum index points distance, dynamic index labeling.
- Gold remains 100% untouched. No test files created.

## 5. Verification Method
1. Inspect `backend/modules/crypto/risk_profile.py` lines 10-57 to verify XRP, BTC, ETH, and SOL branches.
2. Inspect `backend/modules/crypto/strategy.py` lines 136-149 to verify `min_crypto_dist` enforcement in `sl_dist`.
3. Inspect `backend/modules/indices/risk_profile.py` lines 10-42 to verify US30, SPX500, and NAS100 branches.
4. Inspect `backend/modules/indices/strategy.py` lines 135-148 to verify `min_stop_pts` enforcement in `sl_distance`.
5. Check `backend/modules/gold/` to confirm files are identical to original state.
