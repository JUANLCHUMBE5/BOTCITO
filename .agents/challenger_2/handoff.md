# Handoff Report — Challenger 2 (FSM State Machine & Invalidation Challenger)

**Verdict**: **FAIL** (Defects Found — Actionable Fixes Required)

---

## 1. Observation

Adversarial testing was executed against the institutional state machine (backend/signals/institutional_tracker.py), price action setups (backend/signals/institutional_price_action.py), volume setups (backend/signals/institutional_volume.py), and position evaluator (backend/services/position_evaluator.py).

### Verification Commands & Results:
1. **FSM State Transitions (Esperando Retesteo -> Gatillo Confirmado)**:
   - Command: .venv\Scripts\python.exe -c ... (Suite 1)
   - Result: **PASSED**.
     - Setup 1 (Hammer + M5 FVG): WAITING_RETEST -> TRIGGER_CONFIRMED upon retesting proximal FVG border.
     - Setup 2 (50% Equilibrium): WAITING_RETEST -> TRIGGER_CONFIRMED upon touching 50% line and closing in trade direction (green above 50% for LONG, red below 50% for SHORT).
     - Setup 3 (Volume Profile POC): WAITING_RETEST -> TRIGGER_CONFIRMED upon touching POC and closing in direction of bounce.
     - Setup 4 (Volume Imbalance): WAITING_RETEST -> TRIGGER_CONFIRMED upon testing band and closing outside in original trend.
     - Passive touches without directional candle bounce correctly remained in Esperando Retesteo.

2. **Position Evaluator Dynamic Invalidation (evaluate_institutional_invalidation)**:
   - Command: .venv\Scripts\python.exe -c ... (Suite 3)
   - Result: **PASSED**.
     - Setup 2 LONG: Entry 0.5200, SL 0.4800, 50% line 0.5100. Candle closed at 0.5080. evaluate_institutional_invalidation and evaluate_long_position both triggered immediate protective closure (should_close: True, eason: 'institutional_idea_invalidated'). Intercepted loss at -0.0120 instead of full SL loss of -0.0400 (70% risk reduction).
     - Setup 2 SHORT: Triggered protective exit at 0.5120 before full SL at 0.5400.
     - Setup 3 POC LONG & SHORT: Protective exit triggered when POC violated before full SL hit.
     - Setup 1 & Setup 4: Distal boundary breaches triggered protective exit before full SL hit.
     - Regular non-institutional positions were unaffected (should_close: False).

3. **Defects Observed Under Adversarial Stress Testing**:
   - **Bug A (Critical - Stalled TRIGGER_CONFIRMED setup immune to invalidation)**:
     - File: backend/signals/institutional_tracker.py:284-311
     - Code:
       `python
       if setup.is_in_trade:
           ...
           continue
       if setup.is_waiting_retest:
           ...
       `
     - Empirical test command:
       .venv\Scripts\python.exe -c from backend.signals.institutional_tracker import InstitutionalSetupTracker, InstitutionalSetup, STATE_TRIGGER_CONFIRMED; t = InstitutionalSetupTracker(); s = InstitutionalSetup(setup_id='s1', setup_type='equilibrium_50', symbol='XRP/USDT', direction='buy', state=STATE_TRIGGER_CONFIRMED, timeframe_origin='1h', created_at=1000.0, key_level=0.5000, entry_price=0.5000, stop_loss_price=0.4700, take_profit_price=0.5500, level_50=0.5000); t.register_setup(s); t.update_with_candle({'open': 0.5010, 'high': 0.5015, 'low': 0.4750, 'close': 0.4800}); print('s1.state:', s.state); print('s1.is_invalidated:', s.is_invalidated)
     - Output:
       `
       s1.state: Gatillo Confirmado
       s1.is_invalidated: False
       `
     - Verbatim error: A setup in Gatillo Confirmado subjected to a candle closing deeply past the 50% line (close=0.4800 < 50%=0.5000) was NOT invalidated. It remained in Gatillo Confirmado.

   - **Bug B (High - POC Invalidation Discrepancy on Contrary Candle Color)**:
     - File: backend/signals/institutional_tracker.py:566, 578 and backend/services/position_evaluator.py:293, 298
     - Code:
       institutional_tracker.py:566: if c < poc and c < o:
       institutional_tracker.py:578: if c > poc and c > o:
       position_evaluator.py:293: if position.side == LONG and c < poc and c < o:
       position_evaluator.py:298: elif position.side == SHORT and c > poc and c > o:
     - Empirical test command:
       .venv\Scripts\python.exe -c from backend.signals.institutional_tracker import InstitutionalSetupTracker, InstitutionalSetup, STATE_WAITING_RETEST; t = InstitutionalSetupTracker(); s = InstitutionalSetup(setup_id='s_poc', setup_type='volume_profile_poc', symbol='XRP/USDT', direction='buy', state=STATE_WAITING_RETEST, timeframe_origin='15m', created_at=1000.0, key_level=0.6000, entry_price=0.6000, stop_loss_price=0.5800, take_profit_price=0.6500, poc_price=0.6000); t.register_setup(s); t.update_with_candle({'open': 0.5980, 'high': 0.5995, 'low': 0.5970, 'close': 0.5990}); print('State:', s.state)
     - Output:
       `
       State: Esperando Retesteo
       `
     - In position_evaluator.py:
       .venv\Scripts\python.exe -c ... evaluate_institutional_invalidation(pos, candle, config=config, setup=s3) ...
     - Output:
       `
       {'should_close': False, 'reason': '', 'quantity': 0.0}
       `
     - Verbatim error: The entire candle body closed below POC (0.5990 < 0.6000), but because c > o (0.5990 > 0.5980), neither the tracker nor the position evaluator recognized the invalidation.

   - **Bug C (High - Intra-Candle Wick Below 50% Triggers False Invalidation in Tracker Fallback)**:
     - File: backend/signals/institutional_tracker.py:415-419
     - Code:
       `python
       if setup.invalidation_price and setup.invalidation_price > 0:
           if setup.is_long and current_price < setup.invalidation_price:
               return True, fPrecio {current_price:.5f} perforó invalidación LONG en {setup.invalidation_price:.5f}
       `
     - Empirical test command:
       .venv\Scripts\python.exe -c from backend.signals.institutional_tracker import InstitutionalSetupTracker, InstitutionalSetup; t = InstitutionalSetupTracker(); s = InstitutionalSetup(setup_id='s2', setup_type='equilibrium_50', symbol='XRP/USDT', direction='buy', state='IN_TRADE', timeframe_origin='1h', created_at=1000.0, key_level=0.5000, entry_price=0.5200, stop_loss_price=0.4800, take_profit_price=0.6000, level_50=0.5000, invalidation_price=0.5000); t.register_setup(s); t.mark_in_trade('s2'); class MockPos: side = 'LONG'; institutional_setup_id = 's2'; inv, reason = t.check_position_invalidation(MockPos(), current_price=0.4995, candle={'open': 0.5010, 'high': 0.5030, 'low': 0.4990, 'close': 0.5020}); print('Invalidated:', inv, reason)
     - Output:
       `
       Invalidated: True Precio 0.49950 perforó invalidación LONG en 0.50000
       `
     - Verbatim error: Candle closed safely green at 0.5020 (above 50% line 0.5000), but an intra-candle tick at 0.4995 prematurely triggered position invalidation exit.

---

## 2. Logic Chain

1. **Premise 1 (Contract Requirement)**:
   ORIGINAL_REQUEST.md explicitly states:
   - R2: *Si una vela M5 cierra con cuerpo más allá del 50% (en contra), el setup se invalida de inmediato.* (Requires candle body close beyond 50%).
   - R3: *Si una vela cierra con cuerpo al otro lado del POC, la idea se cancela.* (Requires body close on opposite side of POC, regardless of candle color).
   - Dynamic Invalidation: The setup state machine must prevent trading on invalidated setups and protect open positions.

2. **Premise 2 (Inference for Bug A)**:
   In InstitutionalSetupTracker.update_with_candle, line 284 only checks if setup.is_in_trade: and line 293 only checks if setup.is_waiting_retest:.
   When a setup is in STATE_TRIGGER_CONFIRMED, both conditions evaluate to False. Therefore, the candle loop skips TRIGGER_CONFIRMED setups. If the market dumps before order fill, the setup remains in Gatillo Confirmado and get_best_trigger_setup() will return a dead setup.

3. **Premise 3 (Inference for Bug B)**:
   In InstitutionalSetupTracker._evaluate_setup_3_candle and position_evaluator.evaluate_institutional_invalidation, the check adds `and c < o` for LONG and `and c > o` for SHORT.
   A candle can close below POC while being green (e.g. gap down and small green body closing below POC). Under the SMC rule, closing below POC invalidates the bullish thesis. Demanding c < o creates a blind spot where price is on the wrong side of POC but the system fails to invalidate.

4. **Premise 4 (Inference for Bug C)**:
   InstitutionalSetupTracker.check_position_invalidation first checks candle via _check_in_trade_invalidation (which correctly checks c < level_50). If c >= level_50, it returns False.
   However, lines 415-419 fall through to check current_price < setup.invalidation_price. Since setup.invalidation_price is initialized to level_50, any intra-candle wick below 50% causes check_position_invalidation to return True, falsely closing the position on a normal retest wick.

---

## 3. Caveats

1. The core happy-path state machine transitions (WAITING_RETEST -> TRIGGER_CONFIRMED) and basic invalidations under standard candle shapes are implemented and perform well.
2. The dynamic protective stop in position_evaluator.py correctly prevents taking full Stop Loss when a confirmed invalidation occurs.
3. Live MT5 order fill latency was not tested, as MT5 broker connectivity is simulated or mocked in this environment.

---

## 4. Conclusion

**Verdict: FAIL**

While the foundational state transitions and position evaluator integration are implemented, there are 3 critical defects in the FSM state machine and invalidation rules that must be corrected:
1. **Stalled Trigger Invalidation**: Setups in STATE_TRIGGER_CONFIRMED do not get evaluated in update_with_candle, preventing invalidation if the market turns before trade fill.
2. **POC Invalidation Blind Spot**: Requiring c < o (LONG) or c > o (SHORT) allows candles closing on the opposite side of POC to escape invalidation.
3. **50% Wick Premature Exit**: check_position_invalidation falls through to an immediate tick price check against level_50, violating the candle body close rule and closing positions prematurely on retest wicks.

### Recommended Fixes:
1. In InstitutionalSetupTracker.update_with_candle: Add evaluation for elif setup.is_trigger_confirmed:, running setup invalidation checks (_evaluate_setup_X_candle or _check_in_trade_invalidation) and transitioning to STATE_INVALIDATED if breached.
2. In InstitutionalSetupTracker._evaluate_setup_3_candle (lines 566, 578) and position_evaluator.py (lines 293, 298): Remove `and c < o` / `and c > o`, checking solely `c < poc` for LONG and `c > poc` for SHORT.
3. In InstitutionalSetupTracker.check_position_invalidation (lines 415-419): Do not fall through to current_price < setup.invalidation_price if candle is not None and _check_in_trade_invalidation returned False, or ensure setup.invalidation_price refers to the hard wick stop (e.g. anchor_low) rather than level_50.

---

## 5. Verification Method

To independently reproduce and verify each finding, execute the following commands in the workspace root:

`ash
# Verify Bug A (TRIGGER_CONFIRMED immunity to invalidation)
.venv\Scripts\python.exe -c from backend.signals.institutional_tracker import InstitutionalSetupTracker, InstitutionalSetup, STATE_TRIGGER_CONFIRMED; t = InstitutionalSetupTracker(); s = InstitutionalSetup(setup_id='s1', setup_type='equilibrium_50', symbol='XRP/USDT', direction='buy', state=STATE_TRIGGER_CONFIRMED, timeframe_origin='1h', created_at=1000.0, key_level=0.5000, entry_price=0.5000, stop_loss_price=0.4700, take_profit_price=0.5500, level_50=0.5000); t.register_setup(s); t.update_with_candle({'open': 0.5010, 'high': 0.5015, 'low': 0.4750, 'close': 0.4800}); assert s.is_invalidated, f'FAILED: Setup in TRIGGER_CONFIRMED did not invalidate, state is {s.state}'

# Verify Bug B (POC contrary color bypass)
.venv\Scripts\python.exe -c from backend.signals.institutional_tracker import InstitutionalSetupTracker, InstitutionalSetup, STATE_WAITING_RETEST; t = InstitutionalSetupTracker(); s = InstitutionalSetup(setup_id='s_poc', setup_type='volume_profile_poc', symbol='XRP/USDT', direction='buy', state=STATE_WAITING_RETEST, timeframe_origin='15m', created_at=1000.0, key_level=0.6000, entry_price=0.6000, stop_loss_price=0.5800, take_profit_price=0.6500, poc_price=0.6000); t.register_setup(s); t.update_with_candle({'open': 0.5980, 'high': 0.5995, 'low': 0.5970, 'close': 0.5990}); assert s.is_invalidated, f'FAILED: Green candle closing below POC did not invalidate, state is {s.state}'

# Verify Bug C (Intra-candle wick below 50% false invalidation)
.venv\Scripts\python.exe -c from backend.signals.institutional_tracker import InstitutionalSetupTracker, InstitutionalSetup; t = InstitutionalSetupTracker(); s = InstitutionalSetup(setup_id='s2', setup_type='equilibrium_50', symbol='XRP/USDT', direction='buy', state='IN_TRADE', timeframe_origin='1h', created_at=1000.0, key_level=0.5000, entry_price=0.5200, stop_loss_price=0.4800, take_profit_price=0.6000, level_50=0.5000, invalidation_price=0.5000); t.register_setup(s); t.mark_in_trade('s2'); class MockPos: side = 'LONG'; institutional_setup_id = 's2'; inv, _ = t.check_position_invalidation(MockPos(), current_price=0.4995, candle={'open': 0.5010, 'high': 0.5030, 'low': 0.4990, 'close': 0.5020}); assert not inv, 'FAILED: Intra-candle wick falsely invalidated position despite green close above 50%'
`
