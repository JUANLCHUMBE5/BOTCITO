# Scope: Independizar Ejecución de Mercados (Forex, Energy, Crypto, Indices) — Oro Intacto

## Architecture & Objectives
1. **Trader Execution Decoupling (`backend/services/trader.py`)**:
   - Restrict `detect_smc_fvg_fib_setup` and global institutional interception exclusively to Gold symbols (`XAU`, `GOLD`).
   - For all other markets (Forex, Energy, Crypto, Indices), grant sovereign execution priority to `self.market_strategy.analyze_market()`.
2. **Forex Module Hardening (`backend/modules/forex/strategy.py`, `backend/modules/forex/risk_profile.py`)**:
   - Enforce Higher Timeframe (HTF) trend alignment.
   - Implement anti-freefall filter to prevent entering into runaway/parabolic moves against the position.
   - Enforce minimum Stop Loss of 15 pips (0.150 in JPY pairs, 0.0015 in EUR/standard pairs) to eliminate spread-stop hunts.
3. **Energy Module Hardening (`backend/modules/energy/strategy.py`, `backend/modules/energy/risk_profile.py`)**:
   - Mitigate 10-minute whipsaws.
   - Require a minimum 20-period range/consolidation structure before validating trend/momentum entries.
   - Enforce a wide minimum Stop Loss of $0.35 on USOIL to absorb wide MT5 spreads.
4. **Crypto & Indices Sanitization (`backend/modules/crypto/`, `backend/modules/indices/`)**:
   - Clean parameters, ensure robust independent execution.
   - VERIFY that Gold (`backend/modules/gold/`) remains 100% UNTOUCHED.
   - Zero test files in `tests/`.

## Milestones
| # | Name | Scope | Dependencies | Status |
|---|------|-------|-------------|--------|
| M1 | Trader Execution Decoupling | `backend/services/trader.py` | none | DONE |
| M2 | Forex Module Hardening | `backend/modules/forex/` | none | DONE |
| M3 | Energy Module Hardening | `backend/modules/energy/` | none | DONE |
| M4 | Crypto & Indices Sanitization | `backend/modules/crypto/`, `backend/modules/indices/` | none | DONE |
