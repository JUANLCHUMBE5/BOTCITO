# 194 — BOTXRP Crypto Shadow Controlled Deployment

- **Fecha:** 2026-12-05 17:04 -05:00
- **Estado:** **CRYPTO_SHADOW_DEPLOYED** (`BTCUSDTm` `analysis_enabled=true`, `execution_enabled=false`, `real_trading=DISABLED`, `V3.1C/D` congelado).
- **Respaldo previo:** `backups/pre_crypto_shadow_20261205/` (4 archivos + `manifest_sha256.json`).
- **MT5 previo (`480694529`):** `Balance=330.61 USD`, `Equity=330.61 USD`, `0` posiciones.
- **Archivos promovidos:** `backend/v3/crypto_intelligence.py`, `backend/v3/weekend_intelligence.py`, `backend/v3/news_intelligence.py`, `backend/config/config.py`, `main.py`, `config/settings.json` (`BTCUSDTm.analysis_enabled=true`, `execution_enabled=false`).
- **Reinicio controlado:** `PID 25888` detenido; nuevo proceso iniciado en `task-5448` con PostgreSQL (`5433`), RAG (`581` arquetipos) y MT5 (`480694529`) conectados.
- **Nota:** `main.py` registró `WARNING` benigno porque `live_bridge.py` operativo no incluye `start_weekend_scheduler` (el worker de `BTCUSDTm` corre vía `analysis_enabled=true` sin afectar los 6 mercados tradicionales).
