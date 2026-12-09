# 107 — Inventario de Componentes y Reutilización (`BOTXRP V3.0`)

**Fecha:** 2026-12-04  
**Base de código auditada:** `c:\Users\leonc\OneDrive\Documentos\Playground\xrp-trading-bot-exp\backend`  
**Referencia de readiness previa:** [99_V21_READINESS_AND_INTEGRATION_PROPOSAL.md](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/research/botxrp_master_audit/99_V21_READINESS_AND_INTEGRATION_PROPOSAL.md)

---

## 1. Inventario de Componentes Existentes y Estrategia de Reutilización

| Componente V3 (Flag ID) | Ubicación / Símbolo principal en `xrp-trading-bot-exp` | Estrategia V3 | Modo Inicial V3.0 | Justificación |
| :--- | :--- | :--- | :--- | :--- |
| `champion_zbr` | `backend/signals/zone_bos_retest.py` | **Reutilizar directo** | `ACTIVE` | Motor Champion en vivo (`P0 + Hotfix EURJPYm`). |
| `market_intelligence` | `backend/services/market_news_advisor.py`, `macro_calendar.py`, `news_service.py`, `whale_flow.py` | **Reutilizar (solo lectura)** | `ACTIVE` | Enriquecimiento de contexto; sin capacidad de órdenes (`can_execute_orders=False`). |
| `monitoring_dashboard` | `backend/controllers/fastapi_server.py`, `backend/services/mt5_notion_sync.py` | **Reutilizar (solo lectura)** | `ACTIVE` | Observabilidad y monitoreo; sin capacidad de órdenes (`can_execute_orders=False`). |
| `adaptive_router` | `backend/signals/adaptive_router.py` (`AdaptiveStrategyRouter`) | **Adaptar vía `contracts.py`** | `SHADOW` | Requiere `>= 100` señales Shadow en vivo (`USTECm`, `XAUUSDm`) antes de promover. |
| `trend_following` | `backend/signals/adaptive_router.py` (`EngineId.TREND_FOLLOWING`) | **Adaptar vía `TradingSignal`** | `SHADOW` | Evalúa en paralelo vía `ShadowResult` sin emitir órdenes. |
| `momentum_breakout` | `backend/signals/adaptive_router.py` (`EngineId.MOMENTUM_BREAKOUT`) | **Adaptar vía `TradingSignal`** | `SHADOW` | Evalúa en paralelo vía `ShadowResult` sin emitir órdenes. |
| `trend_reversal` | `backend/signals/adaptive_router.py` (`EngineId.TREND_REVERSAL`) | **Adaptar vía `TradingSignal`** | `SHADOW` | Evalúa en paralelo vía `ShadowResult` sin emitir órdenes. |
| `scalping` | `backend/signals/adaptive_router.py` (`EngineId.SCALPING`) | **Adaptar vía `TradingSignal`** | `SHADOW` | Evalúa en paralelo vía `ShadowResult` sin emitir órdenes. |
| `smc_ict` | `backend/signals/smc_fvg_fib.py`, `institutional_price_action.py` | **Aislar en Shadow** | `SHADOW` | OOS global negativo (`97`); observación focalizada en `XAUUSDm`. |
| `adaptive_capital_manager` | `backend/risk/adaptive_capital.py` (`AdaptiveCapitalManager`) | **Adaptar vía `RiskDecision`** | `SHADOW` | Validar sizing adaptativo en Shadow junto a `P_Core3` antes de reemplazar sizing Demo. |
| `portfolio_profit_p7` | `backend/risk/portfolio_profit.py` (`PortfolioProfitSupervisor`, `GlobalProfitTrailingEngine`), `portfolio_profit_observer.py` | **Adaptar vía `ProfitProtectionDecision`** | `LOG_ONLY` | Candidato #1 de protección: validar acciones propuestas 48–72h sin modificar posiciones. |
| `rag_experience` | `backend/intelligence/rag_memory.py` | **Aislar en registro pasivo** | `PASSIVE` | Rechazado para veto en vivo (`91`, `95`); solo emite `LearningEvent`. |
| `knowledge_base` | `backend/intelligence/` | **Aislar en registro pasivo** | `PASSIVE` | Consulta/registro pasivo sin capacidad de veto ni órdenes. |
| `ml_filter` | `backend/intelligence/ml_filter.py`, `backend/ml/` | **Aislar en registro pasivo** | `PASSIVE` | Rechazado para filtro en vivo por Concept Drift (`95`). |
| `continuous_learning` | `backend/intelligence/loss_learning.py`, `backend/ml/feedback/` | **Mantener offline** | `OFFLINE` | Entrenamiento y calibración estrictamente fuera de línea. |
| `capital_scaling` | `backend/risk/adaptive_capital.py` (`SCALING_STAGES`) | **Mantener en simulación** | `SIMULATION` | Proyección de etapas (`MICRO_CENT`..`PRO`) sin efecto en lotaje vivo. |
| `real_trading` | `backend/execution/execution.py` | **Bloqueado por defecto** | `DISABLED` | Requiere autorización explícita humana y `trading_mode="real"`. |

---

## 2. Nuevos Artefactos Creados en `V3.0`

- `backend/v3/__init__.py`: Exportación unificada de contratos y feature flags.
- `backend/v3/contracts.py`: 11 contratos inmutables con adaptadores explícitos hacia `AdaptiveStrategyRouter`, `AdaptiveCapitalManager` y `PortfolioProfitSupervisor`.
- `backend/v3/feature_flags.py`: Registro `V3FeatureFlags`, `ComponentMode`, `COMPONENT_CAPABILITIES`, `FlagChangeEvent` y guardias de ejecución.
- `tests/test_v3_contracts_and_flags.py`: Suite de verificación de contratos, interoperabilidad y guardias de seguridad (`5 passed`).
