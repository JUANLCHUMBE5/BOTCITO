# 162 — BOTXRP V3.1: Integración Final y Preparación para Despliegue Controlado

**Fecha:** 2026-12-04 (`18:23` America/Lima)  
**Rama experimental:** `v3.0-unified` (`c:\Users\leonc\OneDrive\Documentos\Playground\xrp-trading-bot-exp`)  
**Bot Demo activo:** `task-4345` (`xrp-trading-bot`, **intacto**, `6/6` workers, `real_trading = DISABLED`)  
**Respaldo verificado:** `backups/pre_v3_20261204/` (`backend/`, `config/`, `data/`, `main.py`, `pg_snapshot.json`)

---

## 1. Matriz de Verificación de Módulos (144–162)

| Módulo | Archivo | Conectado al Flujo / Uso | Pruebas | Estado |
| :--- | :--- | :--- | :--- | :--- |
| `SymbolAdaptiveSizingEngine` | `backend/risk/symbol_adaptive_sizing.py` | Integrado en `AdaptivePositionScalingEngine` | `test_v3_live_components.py` | Probado |
| `AdaptivePositionScalingEngine` (`×1..×4`) | `backend/risk/adaptive_position_scaling.py` | Experimental Shadow (sin autoridad de ejecución) | `test_v31_rr_and_scaling.py` | Probado |
| `AdaptiveRiskRewardEngine` (`1:2..1:4`) | `backend/risk/adaptive_risk_reward.py` | Experimental Shadow (sin acortar SL) | `test_v31_rr_and_scaling.py` | Probado |
| `VirtualAccountEngine` (`$50..$1,000`) | `backend/v3/virtual_accounts.py` | Conectado en `V3LiveBridge` + persistencia JSON | `test_v31_weekend_virtual_multiaccount.py` | Probado |
| `MultiAccountMT5Coordinator` | `backend/services/multi_account_mt5.py` | Diseño aislado 3 procesos/terminales (`demo_330`, `pilot_100`, `pilot_50`) | `test_v31_weekend_virtual_multiaccount.py` | Probado (sin credenciales externas) |
| `WeekendIntelligenceMode` | `backend/v3/weekend_intelligence.py` | Conectado en `V3LiveBridge` (`BTC` 24/7 vs 6 CFD offline) | `test_v31_crypto_and_news.py` | Probado |
| `CryptoIntelligenceEngine` | `backend/v3/crypto_intelligence.py` | Conectado en `V3LiveBridge` (separa CFD vs spot/derivados) | `test_v31_crypto_and_news.py` | Probado |
| `RealTimeNewsEngine` | `backend/v3/news_intelligence.py` | Conectado en `V3LiveBridge` (`can_trigger_order_directly=False`) | `test_v31_crypto_and_news.py` | Probado |
| `V3LiveBridge` + Deduplicación + `P7` | `backend/v3/live_bridge.py` + `unified_system.py` | Conectado a `Trader._step()` + `data/v3_dedup_state.json` | `test_v3_live_components.py` (`5/5`) | Probado |

---

## 2. Validación Extendida de Bitcoin (`6–12` Meses MT5 Exness)

- **Símbolos verificados en `Exness-MT5Trial11`:**
  - `BTCUSDTm`: **`4,424` velas H1 (`2026-06-01 .. 2026-12-04`, 6 meses)**, `2` pausas > 2h, `50,000` velas M5 (símbolo configurado en `settings.json`).
  - `BTCUSDm`: **`8,760` velas H1 (`2025-12-03 .. 2026-12-04`, 12 meses)**, `1` pausa > 2h, `50,000` velas M5.
- **Backtest causal extendido (`BTCUSDTm` H1, `4,424` velas, IS `60%` / OOS `40%`, costo `-0.06R`, RR `2.5`):**
  - `EXT_H1_TF` (`n=178`): `WR 33.1% | PF 0.88 | Exp -0.082R | OOS +0.091R`
  - `EXT_H1_MB` (`n=214`): `WR 38.3% | PF 1.01 | Exp +0.008R | OOS +0.118R`
  - `EXT_H1_VOL_SHOCK_PROXY` (`n=47`, **proxy técnico de volatilidad, NO feed de noticias reales**): `WR 44.7% | PF 1.15 | Exp +0.084R | OOS +0.208R`
- **Decisión:** `BTCUSDTm` permanece en **Shadow** (`execution_enabled: false`).

---

## 3. Matriz Propuesta de Despliegue (Pendiente de Codex CLI + Autorización)

| Funcionalidad | Estado Propuesto en Demo | Autoridad de Órdenes |
| :--- | :--- | :---: |
| `champion_zbr` | `ACTIVE` | Ejecuta Demo |
| `V3LiveBridge` + Deduplicación `v3_dedup_state.json` + `P7` monotónico | `SHADOW` / `LOG_ONLY` | `0` |
| `VirtualAccountEngine` (`$50..$1,000`) + `Dashboard /api/monitoring` | `PASSIVE` (`read_only=True`) | `0` |
| `WeekendIntelligenceMode` + `CryptoIntelligenceEngine` + `RealTimeNewsEngine` | `SHADOW` / `OFFLINE` | `0` |
| `SymbolAdaptiveSizingEngine` / `AdaptiveRiskRewardEngine` / `AdaptivePositionScalingEngine` (`×1..×4`) | `SHADOW` (hasta auditoría Codex + autorización) | `0` |
| `real_trading` | **`DISABLED`** | Bloqueado |

---

## 4. Bloqueo Actual Antes del Despliegue y Rollback

- **Bloqueo externo:** Codex CLI sigue en límite de cuota hasta las **`6:56 PM`** (`ERROR: You've hit your usage limit... try again at 6:56 PM` verificado a las `18:22`). **No se desplegará nada en `task-4345` hasta completar la auditoría integral de Codex CLI y recibir autorización expresa.**
- **Plan de rollback:** Restaurar `backups/pre_v3_20261204/` (`backend/`, `config/`, `main.py`, `pg_snapshot.json`) y reiniciar únicamente la instancia Demo si surgiera cualquier anomalía tras un futuro despliegue autorizado.
