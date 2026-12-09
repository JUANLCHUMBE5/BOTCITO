# 177 — BOTXRP V3.1: Análisis de Dependencias y Propuesta de Despliegue Modular (`V3.1A`–`V3.1D`)

**Fecha:** 2026-12-05  
**Motivo:** Presentar una alternativa modular verificada tras el veredicto `REJECTED` de Codex Ronda 11 sobre `V3.1C` (Outbox/SQLite/estado en memoria bajo concurrencia extrema).

---

## 1. Mapa de Dependencias Verificado en `xrp-trading-bot-exp`

| Módulo | Componentes | Dependencias internas (`backend.*`) | ¿Depende de `V3.1C` o `V3.1D`? |
|---|---|---|---|
| **V3.1A** | Recuperación 6 mercados (`config/settings.json`), `execution.py`, `SymbolAdaptiveSizingEngine`, `AdaptivePositionScalingEngine`, `AdaptiveRiskRewardEngine` | Solo `adaptive_capital.SymbolSpec` y `symbol_adaptive_sizing` (`execution.py` tiene **0 imports** de `backend.v3`) | **NO** (100% independiente a nivel de módulos). |
| **V3.1B** | `CryptoIntelligenceEngine` (`BTCUSDTm`), `RealTimeNewsEngine`, `WeekendIntelligenceMode` | `Crypto` y `News`: **0 imports** de `backend.*`; `WeekendIntelligenceMode` solo importa `ContinuousLearningPipeline` (`rag_knowledge.py`) | **NO** (solo acoplado en runtime por la fachada `V3LiveBridge`). |
| **V3.1C** | `PortfolioProfitLogOnlyObserver` (P7), `VirtualAccountEngine`, `TransactionalStateStore`, `Transactional Outbox` | Orquestados juntos dentro de `V3LiveBridge` (`live_bridge.py:18-30, 130-146`) y `UnifiedV3System` | Contenedor de los 3 puntos pendientes de Ronda 11. |
| **V3.1D** | `MultiAccountMT5Coordinator`, piloto Demo `$100` | **0 imports** de `backend.*`; no se importa en `backend/` (`multi_account: None` en `settings.json`) | **NO** (100% desacoplado e inactivo). |

---

## 2. Propuesta Concreta de Despliegue Modular (Plan de Integración)

1. **Fase Modular 1 — `V3.1A` (Recuperación de los 6 mercados + Lotaje/RR `Decimal`):**
   - **Alcance:** `config/settings.json` (`USTECm 0.05..0.20`, `US30m 0.05..0.20`, `US500m 0.14..0.56`), `backend/execution/execution.py` (guarda `hard_max_lot` y riesgo monetario), `SymbolAdaptiveSizingEngine`, `AdaptivePositionScalingEngine` (`Decimal`) y `AdaptiveRiskRewardEngine`.
   - **Riesgo:** Bajo. No depende de `TransactionalStateStore`, ni de `Outbox`, ni de `VirtualAccountEngine`.
   - **Pruebas:** `tests/test_p0_isolated.py`, `tests/test_v31_rr_and_scaling.py`, `tests/test_equity_scaling_risk.py`.
2. **Fase Modular 2 — `V3.1B` (Bitcoin Shadow + Noticias + Weekend):**
   - **Alcance:** `CryptoIntelligenceEngine` (`BTCUSDTm` con `analysis_enabled=true`, `execution_enabled=false`), `RealTimeNewsEngine` (resiliencia en `trader.py`) y `WeekendIntelligenceMode` con `ContinuousLearningPipeline()` directo.
   - **Desacople mínimo requerido:** Invocar `CryptoIntelligenceEngine` / `RealTimeNewsEngine` / `WeekendIntelligenceMode` desde un runner ligero sin instanciar `TransactionalStateStore` ni `VirtualAccountEngine` (o añadir flag `enable_v31c_tx=False` en `V3LiveBridge`).
   - **Pruebas:** `tests/test_v31_crypto_and_news.py`.
3. **Fase Modular 3 — `V3.1C` y `V3.1D` (Permanecen en `xrp-trading-bot-exp` hasta cierre):**
   - Resolver los 3 puntos puntuales de Ronda 11 (`snap = self._tx_snapshot` atómico en `committed_summary()`, `VirtualAccountEngine` hidratado desde SQLite si el JSON está corrupto/ausente usando `max(version)` de SQLite como piso, y mover `get_high_water_mark` fuera de `self._lock` + secuencia atómica de `global_version` en `live_bridge.py`), revalidar con Codex y luego habilitar `V3.1C` → `V3.1D`.
