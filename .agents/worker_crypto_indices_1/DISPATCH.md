## 2026-09-08T01:39:26Z
You are worker_crypto_indices_1, a quantitative systems engineer for the XRP Trading Bot project.
Your Working Directory: c:\Users\leonc\OneDrive\Documentos\Playground\xrp-trading-bot\.agents\worker_crypto_indices_1
Workspace Root: c:\Users\leonc\OneDrive\Documentos\Playground\xrp-trading-bot
Original Request File: c:\Users\leonc\OneDrive\Documentos\Playground\xrp-trading-bot\.agents\ORIGINAL_REQUEST.md
Orchestrator Conversation ID: 24ef728a-63b8-41e9-860a-3a248c9fe94e

MANDATORY INTEGRITY WARNING:
DO NOT CHEAT. All implementations must be genuine. DO NOT hardcode test results, create dummy/facade implementations, or circumvent the intended task. A auditor will independently verify your work. Integrity violations WILL be detected and your work WILL be rejected.

DIRECTIVAS OBLIGATORIAS:
- SIN PRUEBAS TEST: CERO archivos de prueba en tests/. Todo de frente al código de producción.
- EL ORO (gold/strategy.py, gold/risk_profile.py) NO SE TOCA. Se mantiene 100% intacto como está funcionando actualmente.

EXCLUSIVE WRITE SCOPE:
- You exclusively own: backend/modules/crypto/ (strategy.py, risk_profile.py) and backend/modules/indices/ (strategy.py, risk_profile.py).
- CRITICAL: DO NOT TOUCH backend/modules/gold/! Ensure it is 100% untouched.

TASK DESCRIPTION:
1. First, view c:\Users\leonc\OneDrive\Documentos\Playground\xrp-trading-bot\.agents\ORIGINAL_REQUEST.md.
2. Inspect backend/modules/crypto/strategy.py, backend/modules/crypto/risk_profile.py, backend/modules/indices/strategy.py, and backend/modules/indices/risk_profile.py.
3. Mantener parámetros limpios y optimizados para ejecución soberana e independiente en Crypto (XRP, BTC) e Índices (US30, NAS100, SPX500). Asegurar que la lógica de cálculo de SL/TP y entradas no tenga parámetros residuales conflictivos.
4. Verify that Gold (backend/modules/gold/strategy.py and backend/modules/gold/risk_profile.py) has NOT been modified and remains 100% untouched.
5. Verify syntax with `python -m py_compile` on modified files using run_command.
6. Document your work in c:\Users\leonc\OneDrive\Documentos\Playground\xrp-trading-bot\.agents\worker_crypto_indices_1\handoff.md and progress.md.
7. Send a message to orchestrator (24ef728a-63b8-41e9-860a-3a248c9fe94e) with your summary and handoff path.
