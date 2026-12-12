# Arquitectura Modular por Capas de Nexus Quantum

> Estado: Arquitectura Clean / Modular por Capas activa en Backend, Machine Learning y Frontend.
> Cumple con los principios de Responsabilidad Única (SRP), Inversión de Dependencias (DIP) y separación estricta de dominios.

El sistema está estructurado en tres grandes subsistemas desacoplados y modulares:

---

## 1. Backend (Python / Domain-Driven Architecture)

Organizado en capas limpias con validación estricta en los límites y adaptadores intercambiables:

```text
backend/
├── application/                     # Puertos de aplicación y supervisión de workers
│   ├── ports.py                     # Contratos/puertos desacoplados del dominio
│   ├── worker_supervisor.py         # Supervisión de hilos/workers por símbolo
│   └── __init__.py
│
├── config/                          # Carga, validación y formateo de configuración
│   ├── config.py                    # load_config, validate_config, uses_mt5_orders
│   ├── config_models.py             # Dataclasses de configuración (AppConfig, StrategyConfig, etc.)
│   ├── formatters.py                # Formateadores de moneda y métricas
│   └── __init__.py
│
├── dtos/                            # Data Transfer Objects (Pydantic I/O Schemas)
│   ├── control.py                   # ControlRequestDTO, ControlResponseDTO
│   ├── market.py                    # CandleDTO, TickerDTO, SymbolListDTO
│   ├── trade.py                     # PositionDTO, TradeRecordDTO
│   └── ai.py                        # SignalEvaluationDTO, LLMAdvisorDTO
│
├── errors/                          # Jerarquía tipada de excepciones de dominio
│   ├── base.py                      # AppBaseException, BrokerError, RiskLimitExceededError
│   └── __init__.py
│
├── middleware/                      # Interceptores y handlers FastAPI
│   ├── auth.py                      # Verificación constante HMAC de tokens Bearer
│   ├── error_handler.py             # Traducción global de excepciones a códigos HTTP
│   └── __init__.py
│
├── execution/                       # Adaptador broker MT5/Paper y ejecución de órdenes
│   ├── exchange_client.py           # ExchangeClient facade (conexión MT5 y mixins)
│   ├── exchange_client_common.py    # Constantes, locks MT5 y UnconfirmedOrderError
│   ├── exchange_market_data.py      # MarketDataMixin (OHLCV, ticks, margen, balance)
│   ├── exchange_orders.py           # OrderExecutionMixin (órdenes, SL/TP, historial)
│   ├── execution.py                 # OrderExecutor facade
│   ├── execution_entry.py           # EntryExecutionMixin (sizing, validaciones y trazas)
│   ├── execution_dispatch.py        # EntryDispatchMixin (envío MT5/Paper y enlaces de traza)
│   ├── execution_closes.py          # OrderCloseMixin (cierres totales/parciales)
│   └── execution_risk_budget.py     # Cálculo de presupuesto de riesgo por entrada
│
├── intelligence/                    # Motores de IA/ML, LLM y memoria operativa
│   ├── ai_filter.py                 # Filtro de señales por IA
│   ├── automatic_llm.py             # Revisión automática de planes con LLM
│   ├── llm_advisor.py               # Asesoría LLM sobre contexto de mercado
│   ├── loss_learning.py             # Aprendizaje de pérdidas operativas
│   ├── ml_filter.py                 # EntryQualityModel (pipeline ML activo en producción)
│   └── rag_memory.py                # RAGMemoryEngine (memoria de operaciones previas)
│
├── markets/                         # Perfiles de riesgo y estrategias por clase de activo
│   ├── registry.py                  # Detección de categoría de mercado (detect_market_category)
│   ├── base/                        # BaseStrategy, MarketCategory, MarketSession
│   ├── crypto/                      # Perfil y estrategia para criptoactivos
│   ├── energy/                      # Perfil y estrategia para energía
│   ├── equities/                    # Perfil y estrategia para acciones
│   ├── forex/                       # Perfil y estrategia para divisas (ForexRiskProfile)
│   ├── indices/                     # Perfil y estrategia para índices
│   └── metals/                      # Perfil y estrategia para metales (XAU/XAG)
│
├── controllers/                     # Controladores y API REST / ASGI
│   ├── fastapi_server.py            # Servidor FastAPI v2 (Endpoints /api/v2/*)
│   ├── bot_controller.py            # Control de estado de ciclo de vida del bot
│   ├── dashboard_queries.py         # Boundary de consultas de dashboard
│   └── web_server.py                # Servidor HTTP clásico de transición
│
├── services/                        # Casos de uso y orquestación de negocio
│   ├── trader.py                    # AccountTrader (Ciclo de trading por símbolo)
│   ├── position_evaluator.py        # Evaluación de trailing stop y protección de beneficios
│   ├── reconciliation.py            # Reconciliación broker-almacenamiento
│   ├── news_service.py              # Análisis de sentimiento
│   └── notifier.py                  # Notificaciones push Telegram
│
├── risk/                            # Motores de riesgo y dimensionamiento de capital
│   ├── risk.py                      # AccountState, Circuit Breakers, Drawdown Guards
│   ├── strategy.py                  # MomentumStrategy, SL/TP adaptativos
│   └── signal_coordinator.py        # Ranking multi-activo de señales
│
├── signals/                         # Análisis cuantitativo y confluencias
│   ├── indicators.py                # Indicadores técnicos fundamentales
│   ├── zones.py                     # SMC (Order Blocks, FVG, Liquidez)
│   └── confluence.py                # Ponderador multi-timeframe de confluencias
│
├── storage/                         # Modelos y esquemas DDL
│   ├── models.py                    # Dataclass Position y modelos de persistencia
│   ├── db_schema.py                 # DDL SQLite / Postgres
│   └── storage.py                   # Adapter de base de datos
│
└── v3/                              # Subsistemas v3 (Shadow/Demo, trazabilidad y RAG)
    ├── contracts.py                 # Contratos y DTOs v3
    ├── feature_flags.py             # Flags de activación v3
    ├── intelligence*.py             # Análisis de liquidez, MTF, oportunidad y posición
    ├── live_bridge.py               # Puente de ejecución y WeekendIntelligenceMode
    ├── prospective_trace*.py        # ProspectiveTraceStore (trazabilidad prospectiva SQLite)
    ├── rag_knowledge*.py            # Pipeline y motor de conocimiento RAG v3
    ├── signal_generator.py          # Generador de señales v3
    └── unified_system*.py           # Orquestación unificada y shadow lab
```

---

## 2. Machine Learning / MLOps Pipeline (`backend/ml/`)

Pipeline estandarizado de Machine Learning financiero diseñado para evitar sesgo prospectivo (*look-ahead bias*):

```text
backend/ml/
├── data/                            # Ingesta y validación de datasets
│   ├── dataset_loader.py            # TimeSeriesPurgedKFold (Purged & Embargoed Cross-Validation)
│   └── __init__.py
│
├── features/                        # Extracción y vectorización idéntica train/serving
│   ├── feature_pipeline.py          # MLFeaturePipeline (vectorización normalizada a 45+ features)
│   └── __init__.py
│
├── registry/                        # Almacenamiento, versionado y metadata de modelos
│   ├── model_registry.py            # MLModelRegistry (Carga con lazy-load y caché)
│   └── __init__.py
│
├── serving/                         # Inferencia en tiempo real de baja latencia (<2ms)
│   ├── inference_service.py         # MLInferenceService con fallback seguro
│   └── __init__.py
│
└── feedback/                        # Ciclo continuo de retroalimentación
    ├── drift_and_loss.py            # MLFeedbackLoop (Filtrado de patrones perdedores)
    └── __init__.py
```

---

## 3. Frontend (React 19 + TypeScript + Vite)

Estructurado bajo **Feature-Sliced Architecture / Modular por Dominio**:

```text
frontend/src/
├── core/                            # Configuración global y núcleo
│   ├── config/                      # APP_CONFIG (Constantes, intervalos, defaults)
│   └── http/                        # Cliente apiFetch tipado con auth token
│
├── features/                        # Módulos de dominio completamente autocontenidos
│   ├── bot-control/                 # Header, KpiTickerBar, Footer, useBotStatus, useBotControls
│   ├── chart-market/                # CandleChart, InstitutionalPanel, TechAnalysisPanel, useCandleData
│   ├── positions/                   # PositionsTable
│   ├── trades/                      # TradesHistoryTable, SymbolPerformance, useTradesHistory
│   ├── audit-log/                   # AuditLogTable, useAuditLog
│   └── ai-engine/                   # AIEnginePanel, ExperimentsTable, useExperimentLeaderboard
│
├── pages/                           # Vistas completas de página
│   └── DashboardPage.tsx            # Ensamblador de los módulos de feature
│
├── App.tsx                          # Punto de entrada de vista (Renderiza DashboardPage)
└── styles/                          # Design tokens desacoplados (theme.css, global.css, index.css)
```

---

## Verificación y Calidad de Código

- **Backend:** 100% de la suite de pruebas unitarias (`.venv\Scripts\python.exe -m pytest tests -x -q`) pasando (360/360 pruebas).
- **ML Pipeline:** Validación cruzada purgada y pipeline de inferencia testeados y activos.
- **Frontend:** Build de producción TypeScript + Vite (`npm run build`) validado y compilado en `web/`.
