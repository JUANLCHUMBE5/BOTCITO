# 206 — BOTXRP Local Data Intelligence & Shadow Monitoring

- **Fecha:** 2026-12-05 18:13 -05:00
- **Bot Operativo (`V3.1A/B`):** Activo sin interrupciones (`http://localhost:8082/api/status` `HTTP 200`, `Balance=330.61 USD`, `Equity=330.61 USD`, `MT5_POS=0`, `MT5_ORD=0`).
- **Monitoreo `BTCUSDTm` Shadow (~1h05m desde `17:04:16`):**
  - `6,236` líneas post-reinicio | **`827` registros `BTCUSDTm`** | **`0` errores**.
  - Latencias `BTCUSDTm`: `P50=14.10 ms`, `P95=108.53 ms`.
  - Último ciclo: `2026-12-05 18:09:33,291 | symbol=BTCUSDTm | signals=3 | cycles=6218 | p7=HOLD | orders_v3=0 | latency_ms=62.27`.

## 1. Inventario Local de Datos Históricos, ML y RAG (`xrp-trading-bot/data/`)
- **Raw M1 (`data/training/raw/*.csv.gz`):** `BTCUSDTm` (`2.72 MB`), `XAUUSDm` (`2.76 MB`), `USTECm` (`2.48 MB`), `US500m` (`1.93 MB`), `US30m` (`1.90 MB`), `EURJPYm` (`1.76 MB`), `EURUSDm` (`1.51 MB`), `GBPUSDm` (`1.61 MB`), `USOILm` (`0.57 MB`), `USDJPYm` (`0.45 MB`).
- **Raw Extended M1 (`data/training/raw_extended/`):** `BTCUSDTm_M1.csv.gz` (`16.50 MB`), `EURUSDm_M1.csv.gz` (`10.43 MB`).
- **Processed Entry Samples (`data/training/processed/*.csv.gz`):** `BTCUSDTm` (`45.36 MB`), `EURUSDm` (`27.08 MB`), `XAUUSDm` (`20.62 MB`), `USTECm` (`20.36 MB`), `US500m` (`16.48 MB`), `US30m` (`16.11 MB`), `EURJPYm` (`14.42 MB`), `GBPUSDm` (`13.17 MB`), `USOILm` (`5.11 MB`), `USDJPYm` (`3.29 MB`).
- **Modelos ML (`data/models/*.joblib`):** `entry_quality.joblib` (`0.47 MB`), `entry_quality_crypto.joblib` (`0.49 MB`), `entry_quality_energy.joblib` (`0.48 MB`), `entry_quality_forex.joblib` (`0.49 MB`), `entry_quality_gold.joblib` (`0.49 MB`), `entry_quality_indices.joblib` (`0.49 MB`).
- **Memoria RAG (`data/memory/`):** `rag_trade_memory.json` (`1.05 MB`, `581` arquetipos), `rag_trade_memory.backup.json` (`1.31 MB`).
- **Mecanismo seguro para experimentos de Codex Cloud:** Ejecutar scripts de backtesting/ML en `xrp-trading-bot-exp` leyendo `data/training/` en modo solo lectura sin tocar `xrp-trading-bot` operativo ni subir datos/modelos a GitHub.

## 2. Validación de PR #1 en Windows (`botxrp-github-clean`)
- **Rama / Commit:** `origin/qa/cross-platform-cloud-testing` (`44212e6` — *"Record BOTXRP Cloud benchmark and cross-platform QA standard"*).
- **Resultado `python -m pytest -q tests` en Windows:** **`374 passed, 0 failed, 0 skipped in 179.67s`** (incluyendo prueba del mutex Win32).
