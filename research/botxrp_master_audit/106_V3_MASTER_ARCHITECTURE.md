# 106 — Arquitectura Maestra `BOTXRP V3.0` (Unified)

**Fecha:** 2026-12-04  
**Rama experimental:** `xrp-trading-bot-exp` (`v3.0-unified`)  
**Entorno Demo activo (intacto):** `xrp-trading-bot` (`P0 + Hotfix EURJPYm`, sin modificaciones operativas)

---

## 1. Propósito de `V3.0 Unified`

Unificar los módulos probados y experimentales de `BOTXRP` bajo una **arquitectura por capas con contratos tipados inmutables** (`backend/v3/contracts.py`) y **gobernanza estricta por feature flags** (`backend/v3/feature_flags.py`), garantizando:

1. **Aislamiento total entre ejecución Demo activa, Shadow Lab, Observación Pasiva y Real Trading.**
2. **Cero autopromoción automática** (`auto_promotion_enabled = False` fijo).
3. **Interoperabilidad directa** con `AdaptiveStrategyRouter`, `AdaptiveCapitalManager` y `PortfolioProfitSupervisor` (`P7`).
4. **Fail-safe por defecto** ante configuraciones inválidas o no autorizadas.

---

## 2. Diagrama de Capas y Flujo de Datos

```text
[Market Data & Feeds]
        │
        ▼
  MarketSnapshot ──► MarketContext (Regime + Session + Market Intelligence)
        │
        ▼
  [Signal Engines] ──► TradingSignal
        │   ├── Champion ZBR (ACTIVE)
        │   └── TF / MB / TR / Scalping / SMC-ICT (SHADOW)
        ▼
  [AdaptiveStrategyRouter] ──► StrategyDecision (ACTIVE o SHADOW)
        │
        ▼
  [AdaptiveCapitalManager] ──► RiskDecision (ACTIVE o SHADOW)
        │
        ▼
  [Runtime Feature Flag Guard: can_execute_orders(component)]
        ├── True (solo ACTIVE + autorizado) ──► ExecutionDecision (dry_run=False/Demo)
        └── False (SHADOW/LOG_ONLY/PASSIVE)  ──► ShadowResult (sin órdenes reales)
        │
        ▼
  [Portfolio Layer]
        ├── PositionState / PortfolioState
        └── PortfolioProfitSupervisor P7 ──► ProfitProtectionDecision (LOG_ONLY -> ACTIVE)
        │
        ▼
  [Telemetry & Offline Learning]
        └── LearningEvent ──► RAG Experience / Knowledge Base / ML Filter (PASSIVE / OFFLINE)
```

---

## 3. Contratos Comunes (`backend/v3/contracts.py`)

Todos los contratos son `@dataclass(frozen=True)` para impedir mutaciones accidentales entre etapas:

| Contrato | Rol en el pipeline | Compatibilidad verificada |
| :--- | :--- | :--- |
| `MarketSnapshot` | Foto puntual de mercado, ATR, spread y sesión Lima | `to_router_snapshot()` / `from_router_snapshot()` |
| `MarketContext` | Régimen, bloqueos macro/noticias, sesgo de Market Intelligence | `MarketRegime` (`adaptive_router.py`) |
| `TradingSignal` | Señal normalizada de cualquier motor (`intraday_zbr`, `tf`, etc.) | `to_engine_signal()` (`EngineSignal`) |
| `StrategyDecision` | Resultado de arbitraje y compuertas del router | `from_router_decision(RouterDecision)` |
| `RiskDecision` | Tamaño de posición, riesgo %/$ y modo de recuperación | `from_sizing_decision(SizingDecision)` |
| `ExecutionDecision` | Intención o resultado de ejecución en el borde del broker | Guardado por `can_execute_orders()` |
| `PositionState` | Foto inmutable de posición abierta | `to_portfolio_snapshot()` / `from_portfolio_snapshot()` |
| `PortfolioState` | Estado agregado de cuenta, exposición y zonas consumidas | `to_router_portfolio_state()` |
| `ProfitProtectionDecision` | Decisión de trailing global y protección de sesión (`P7`) | `from_portfolio_evaluation(PortfolioEvaluation)` |
| `LearningEvent` | Evento estructurado para telemetría pasiva de RAG/ML | `to_dict()` |
| `ShadowResult` | Registro no ejecutable de componentes en `SHADOW` / `LOG_ONLY` | `to_dict()` con `config_hash` |

---

## 4. Principios de Seguridad Operativa

1. **Separación Demo / Real:** `trading_mode="demo"` por defecto; `real_trading=DISABLED` bloqueado salvo autorización explícita (`real_trading_authorized=True`, `real_trading_authorized_by` no vacío y `trading_mode="real"`).
2. **Guardias en tiempo de ejecución:** Ningún componente en `SHADOW`, `LOG_ONLY`, `PASSIVE`, `OFFLINE`, `SIMULATION` o `DISABLED` puede ejecutar órdenes ni modificar posiciones (`can_execute_orders()` y `can_modify_positions()` devuelven `False`).
3. **Trazabilidad:** Toda transición de modo genera un `FlagChangeEvent` con `config_hash` SHA-256 antes/después, actor y motivo obligatorio.
4. **Verificación inicial:** `tests/test_v3_contracts_and_flags.py` (`5 passed in 2.46s`).
