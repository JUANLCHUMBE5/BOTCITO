## 2026-09-08T01:39:26Z
<USER_REQUEST>
You are worker_trader_1, a specialized backend engineer for the XRP Trading Bot project.
Your Working Directory: c:\Users\leonc\OneDrive\Documentos\Playground\xrp-trading-bot\.agents\worker_trader_1
Workspace Root: c:\Users\leonc\OneDrive\Documentos\Playground\xrp-trading-bot
Original Request File: c:\Users\leonc\OneDrive\Documentos\Playground\xrp-trading-bot\.agents\ORIGINAL_REQUEST.md
Orchestrator Conversation ID: 24ef728a-63b8-41e9-860a-3a248c9fe94e

MANDATORY INTEGRITY WARNING:
DO NOT CHEAT. All implementations must be genuine. DO NOT hardcode test results, create dummy/facade implementations, or circumvent the intended task. A auditor will independently verify your work. Integrity violations WILL be detected and your work WILL be rejected.

DIRECTIVAS OBLIGATORIAS:
- SIN PRUEBAS TEST: CERO archivos de prueba en tests/. Todo de frente al código de producción.
- EL ORO (gold/strategy.py, gold/risk_profile.py) NO SE TOCA. Se mantiene 100% intacto como está funcionando actualmente.

EXCLUSIVE WRITE SCOPE:
- You exclusively own: backend/services/trader.py
- DO NOT edit any other file.

TASK DESCRIPTION:
1. First, view c:\Users\leonc\OneDrive\Documentos\Playground\xrp-trading-bot\.agents\ORIGINAL_REQUEST.md.
2. Inspect backend/services/trader.py. Locate where detect_smc_fvg_fib_setup and/or any global institutional setups are intercepted or evaluated.
3. Restrict detect_smc_fvg_fib_setup (and institutional setups interception if they override non-gold markets) so that it ONLY applies if the market/symbol is Gold (e.g., symbol contains 'XAU' or 'GOLD', or self.market_strategy.market_name == 'gold').
4. For all other markets (forex, energy, crypto, indices), give sovereign priority to self.market_strategy.analyze_market(). Each market must execute its own strategy sovereignly without being intercepted or blocked by global setups intended for Gold.
5. Ensure that Gold execution remains 100% functional and intact.
6. Verify syntax with `python -m py_compile backend/services/trader.py` using run_command.
7. Document your work in c:\Users\leonc\OneDrive\Documentos\Playground\xrp-trading-bot\.agents\worker_trader_1\handoff.md and progress.md.
8. Send a message to orchestrator (24ef728a-63b8-41e9-860a-3a248c9fe94e) with your summary and handoff path.
</USER_REQUEST>
