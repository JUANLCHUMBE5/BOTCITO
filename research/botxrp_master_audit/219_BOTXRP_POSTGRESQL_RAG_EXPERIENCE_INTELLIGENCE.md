# 219 — BOTXRP PostgreSQL RAG Experience Intelligence

- **Fuente:** `positions` (`828`) + `trades` (`3,362`) reconciliados con MT5, complementando `rag_trade_memory.json` (`581` entradas).
- **Uso:** Construir memoria experimental independiente en `xrp-trading-bot-exp` segmentada por mercado, estrategia, dirección y régimen, sin sobrescribir la memoria operativa.
