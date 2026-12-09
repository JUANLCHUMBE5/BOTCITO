# 184 — V3.1A/B Controlled Demo Deployment & Observation Baseline

- **Fecha:** 2026-12-05 10:49:58 -05:00
- **Estado:** **V3.1A/B — DEMO_OPERATIONAL**
- **Cuenta:** Exness Demo `480694529` (`Exness-MT5Trial11`)
- **Commit base operativo:** `92e653102642ef83f4dca6ee9926a2c9a3131efc` + promoción modular V3.1A/B (`enable_v31c_tx=False`, `real_trading=DISABLED`, `BTCUSDTm` Shadow-only)
- **Respaldos verificados:** `backups/pre_v31_final_20261205/` (309 archivos) y `backups/pre_v31ab_deploy_20261205/` (169 archivos con `manifest_sha256.json`)

## 1. Validación previa y pruebas operativas
- **MT5:** `480694529` en `Exness-MT5Trial11`, `balance=330.61 USD`, `equity=330.61 USD`, `0` posiciones abiertas, `0` órdenes pendientes.
- **PostgreSQL:** `127.0.0.1:5433`, DB `trading_bot`, conexión exitosa.
- **Pytest operativo (`python -m pytest tests -q`):** **`299 passed, 0 failed in 64.94s`**.

## 2. Especificaciones MT5 de los 6 mercados + BTCUSDTm
| Símbolo | Vol Min | Vol Max | Step | Tick Size | Tick Value | Spread | Bid | Ask |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `USTECm` | 0.05 | 500.0 | 0.01 | 0.01 | 0.01 | 90 | 26894.61 | 26895.51 |
| `US500m` | 0.14 | 1000.0 | 0.01 | 0.01 | 0.01 | 40 | 7296.0 | 7296.4 |
| `US30m` | 0.05 | 500.0 | 0.01 | 0.1 | 0.1 | 13 | 50786.4 | 50787.7 |
| `XAUUSDm` | 0.01 | 200.0 | 0.01 | 0.001 | 0.1 | 220 | 3794.611 | 3794.831 |
| `EURUSDm` | 0.01 | 200.0 | 0.01 | 1e-05 | 1.0 | 6 | 1.08273 | 1.08279 |
| `EURJPYm` | 0.01 | 200.0 | 0.01 | 0.001 | 0.6222 | 55 | 173.981 | 174.036 |
| `BTCUSDTm` (Shadow) | 0.01 | 200.0 | 0.01 | 0.01 | 0.01 | 640 | 42392.62 | 42399.02 |

## 3. Línea base de observación (20 sesiones efectivas)
- **Balance / Equity inicial:** `330.61 USD` / `330.61 USD`
- **Versión:** `V3.1A/B` (sin `V3.1C/D`)
- **Mercados habilitados:** `USTECm`, `US500m`, `US30m`, `XAUUSDm`, `EURUSDm`, `EURJPYm` (`BTCUSDTm` solo análisis Shadow)
- **Nota de calendario:** Fines de semana con mercados tradicionales cerrados no se contabilizan como sesiones efectivas de los 6 mercados.

## 4. Matriz final
| Componente | Estado | Evidencia | Riesgo residual |
| :--- | :--- | :--- | :--- |
| `V3.1A/B` (Sizing, Scaling, RR) | `DEMO_OPERATIONAL` | Codex `APPROVED` + `299 passed` | Bajo (monitorear primeras 20 sesiones) |
| `V3.1C/D` (TX/Multi-Account) | `FROZEN` | Desactivado (`enable_v31c_tx=False`) | Ninguno en Demo actual |
| `BTCUSDTm` | `SHADOW_ONLY` | `execution_enabled=false` | Ninguno (0 órdenes reales) |
| `real_trading` | `DISABLED` | Config y guardas activas | Ninguno |
| Rollback | `READY` | `backups/pre_v31ab_deploy_20261205/` + `pre_v31_final_20261205/` | Ninguno |
