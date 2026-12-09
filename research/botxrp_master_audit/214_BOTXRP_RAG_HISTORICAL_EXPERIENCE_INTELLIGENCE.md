# 214 — BOTXRP RAG Historical Experience Intelligence

- **Archivo auditado:** `data/memory/rag_trade_memory.json` (`1.05 MB`, `581` entradas).
- **Esquema:** `symbol`, `direction`, `setup`, `features`, `pnl_usd`, `won`, `timestamp`, `risk_usd`, `pnl_r`, `asset_family`, `session`, `regime`.
- **Distribución:** `BTCUSDTm: 153`, `XAUUSDm: 150`, `US500m: 38`, `USDJPYm: 32`, `USTECm: 32`, `EURJPYm: 31`, `EURUSDm: 29`, `ETHUSDm: 26`, `USOILm: 19`, `US30m: 16`.
- **Recomendación:** Mantener `rag_trade_memory.json` intacto en operativo y construir una memoria experimental separada filtrando duplicados y validando causalidad pre-entrada.
