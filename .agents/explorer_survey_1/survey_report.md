# Informe de Relevamiento Técnico y Arquitectura del Motor de Trading
## Explorer 1 — Backend Pipeline Explorer

**Fecha de Relevamiento:** 2026-09-08  
**Ruta del Proyecto:** `c:\Users\leonc\OneDrive\Documentos\Playground\xrp-trading-bot`  
**Estado Operativo:** Modo `real` en MetaTrader 5 (Exness Demo), con capacidad dual `paper` / `real`.

---

## 1. Resumen Ejecutivo

El sistema **Nexus Quantum** es un bot de trading automatizado de arquitectura modular por capas desacopladas, diseñado para MetaTrader 5 (conector Exness / MT5) y con soporte para simulación interna (`paper`). El núcleo de ejecución está compuesto por hilos autónomos por símbolo (`AccountTrader`), un ejecutor transaccional de órdenes (`OrderExecutor`), un evaluador dinámico de trailing/breakeven (`position_evaluator.py`), un coordinador de cartera con ranking multi-par (`PortfolioSignalCoordinator`), y una API REST integrada (`WebDashboardServer`) que sirve tanto endpoints JSON como la aplicación web compilada en React + TypeScript + Vite.

Actualmente, el pipeline opera en un ciclo de sondeo periódico (default 2s) que consulta velas de 1 minuto (`1m`), mientras que las temporalidades superiores (5m, 15m, 1h, 4h, 1d) se obtienen mediante llamadas periódicas cacheadas (TTL de 20s). Sin embargo, el contexto multitemporal actual sólo retiene métricas derivadas (flags booleanos y medias) y descarta los `DataFrames` crudos de H1, M15 y M5.

Para soportar con exactitud matemática y sin latencia los **4 nuevos setups institucionales** requeridos (Martillo H1 + Micro M5, 50% Equilibrio Institucional H1, Volume Profile + POC, y Volume Imbalance M15 de cuerpos) y sincronizarlos con la visualización web y el control de riesgo estricto, se presenta este mapa detallado estructurado en los **5 módulos de entrega**.

---

## 2. Mapa Arquitectónico del Repositorio

```text
xrp-trading-bot/
├── backend/
│   ├── config/
│   │   ├── config.py             # AppConfig, AccountConfig, StrategyConfig, MT5Config, etc.
│   │   └── formatters.py         # Formateo de divisas y strings de auditoría
│   ├── controllers/
│   │   ├── bot_controller.py     # BotController: control de pausa, force close, perfil, riesgo
│   │   └── web_server.py         # Servidor HTTP multihilo (ThreadingHTTPServer) con API REST (/api/*)
│   ├── execution/
│   │   ├── exchange_client.py    # ExchangeClient (wrapper MT5 con mutex threading.RLock)
│   │   └── execution.py          # OrderExecutor (sizing, SL, órdenes de mercado en MT5, paper ledger)
│   ├── intelligence/
│   │   ├── ai_filter.py          # SignalDecision y heurística
│   │   ├── ml_filter.py          # EntryQualityModel (inferencia scikit-learn opcional)
│   │   ├── local_ai.py           # LocalNeuralEngine (red diagnóstica)
│   │   └── rag_memory.py         # RAGMemoryEngine (memoria vectorial de trades)
│   ├── modules/                  # Estrategias modulares por activo (crypto, forex, gold, indices, energy)
│   │   ├── base/base_strategy.py # BaseMarketStrategy y MarketAnalysisResult
│   │   └── registry.py           # MarketStrategyRegistry
│   ├── risk/
│   │   ├── risk.py               # AccountState, AccountRuntime (reserva atómica), circuit breaker
│   │   ├── strategy.py           # MomentumStrategy y cálculo base de SL
│   │   ├── grid_strategy.py      # AdaptiveGridStrategy
│   │   └── signal_coordinator.py # PortfolioSignalCoordinator (ventana de ranking global de 3s)
│   ├── services/
│   │   ├── trader.py             # AccountTrader (worker principal de trading por símbolo)
│   │   ├── position_evaluator.py # evaluate_long/short_position (trailing, ratchet profit lock, BE)
│   │   ├── reconciliation.py     # Reconciliación con MT5 ante desincronización
│   │   ├── structure_exit.py     # Salida preventiva por quiebre de estructura
│   │   ├── news_service.py       # Sentimiento de noticias
│   │   └── trader_reporting.py   # build_market_snapshot_dict y reportes de estado
│   ├── signals/
│   │   ├── indicators.py         # EMA, RSI, MACD, ATR, ADX, velas japonesas, BOS, régimen
│   │   ├── zones.py              # Zonas de soporte/resistencia, liquidez inducida, sesiones
│   │   ├── timeframes.py         # Contexto HTF cerrado (5m, 15m, 1h, 4h, 1d)
│   │   ├── confluence.py         # Motor de fusión y ponderación de señales
│   │   ├── experiment.py         # Setups experimentales (breakout, pullback, scalp M1, etc.)
│   │   └── smc_fvg_fib.py        # Setup institucional SMC FVG + Fibonacci HTF
│   └── storage/
│       ├── models.py             # Dataclass Position
│       ├── db_schema.py          # Esquemas SQLite / PostgreSQL
│       └── storage.py            # Repositorio dual (persistencia de trades, snapshots, auditoría)
├── frontend/                     # Aplicación React + TypeScript + Vite
│   ├── src/
│   │   ├── components/Chart/     # CandleChart.tsx (renderizador de velas sobre HTML5 Canvas)
│   │   ├── types/market.types.ts # Tipos de mercado, snapshot y velas
│   │   └── api/                  # Clientes HTTP hacia el backend
│   └── package.json              # Vite 6, React 19, TypeScript
├── web/                          # Bundle compilado de producción servido por web_server.py
├── config/settings.json          # Configuración operativa activa
└── main.py                       # Orquestador del proceso global del bot
```

---

## 3. Análisis de Módulos de Ejecución Central

### 3.1. `AccountTrader` (`backend/services/trader.py`)
- **Tipo:** `threading.Thread` (un hilo por símbolo activo).
- **Ciclo Principal (`run` y `_run_once`):**
  1. Descarga OHLCV del timeframe base (`app_config.timeframe`, default `1m`) mediante `client.fetch_ohlcv(symbol, tf, limit=220, include_current=True)`.
  2. Calcula indicadores técnicos completos llamando a `add_indicators(build_dataframe(raw_ohlcv))`.
  3. Divide el DataFrame mediante `split_live_and_closed_frame`:
     - `live_row`: vela en formación (índice `-1`).
     - `closed_frame`: velas históricas completamente cerradas (índices `0` a `-2`).
     - `signal_row`: última vela cerrada (`closed_frame.iloc[-1]`), utilizada para señales sin sesgo de anticipación (*look-ahead bias*).
  4. Genera `market_context` consultando `self._get_market_context(signal_row)`:
     - Itera sobre `[("5m", "5m"), ("15m", "15m"), ("1h", "1h"), ("4h", "4h")]`.
     - Invoca `build_closed_timeframe_context` y `build_daily_liquidity_context`.
     - Aplica una caché en memoria con TTL de 20 segundos.
  5. Sincroniza balances y reconcilia posiciones externas de MT5 (`_sync_wallet_balances`, `_reconcile_exchange_position`).
  6. Evalúa el interruptor general de pérdidas diarias (`circuit_breaker_reached`). Si se activa, liquida la posición inmediatamente.
  7. **Bifurcación de Estado:**
     - Si existe una posición abierta: ejecuta `_manage_open_position`.
     - Si no hay posición abierta: ejecuta `_evaluate_signals`.
  8. Guarda y publica el snapshot para la web (`_update_snapshot`, `_save_snapshot`).

### 3.2. `PositionEvaluator` (`backend/services/position_evaluator.py`)
- **Funciones Centrales:** `evaluate_long_position(position, row, config)` y `evaluate_short_position(position, row, config)`.
- **Mecanismos de Protección Dinámica:**
  1. **Stop de Tiempo Desprotegido:** Si `max_unprotected_hold_minutes` se cumple y no hay breakeven/trailing armado, cierra la posición.
  2. **Ratchet Profit Lock (`_apply_small_profit_protection`):**
     - Registra el pico favorable de ganancia (`favorable_peak_pnl_usd`).
     - Establece escalones de ganancia mínima garantizada:
       - Pico $\ge \$20 \rightarrow$ piso $\$16.00$.
       - Pico $\ge \$12 \rightarrow$ piso $\$9.00$.
       - Pico $\ge \$7 \rightarrow$ piso $\$5.00$.
       - Pico $\ge \$4 \rightarrow$ piso $\$2.80$.
       - Pico $\ge \$3 \rightarrow$ piso $\$2.10$.
       - Pico $\ge \$2 \rightarrow$ piso $\$1.35$.
       - Pico $\ge \$1 \rightarrow$ piso $\$0.55$.
       - Pico $\ge \$0.70 \rightarrow$ piso $\$0.30$.
     - Sube dinámicamente `position.stop_loss_price` al piso calculado.
  3. **Break-Even Calibrado:** Al superar `breakeven_trigger_pct`, el SL sube a `entry_price + cost_offset` (cubriendo comisiones de apertura y salida más buffer de seguridad).
  4. **Trailing Stop:** Si el precio supera `trailing_activation_pct`, se calcula `highest_price * (1 - trailing_distance_pct)` para LONG y se sube el SL.
  5. **Detección de Agotamiento de Momentum (`momentum_exhaustion_exit`):** Cierra anticipadamente con ganancia positiva ante patrones de reversión extrema de velas o RSI de 1m $>76$ / $<24$.
  6. **Take Profit y Stop Loss Base:** Si el precio de mercado toca `position.take_profit_price` o cruza `position.stop_loss_price`, devuelve `should_close = True`.

### 3.3. `OrderExecutor` (`backend/execution/execution.py`)
- **Cálculo y Sizing de Entrada:**
  - Determina `loss_per_lot = abs(entry_price - sl_price) * contract_size`.
  - En modo `real`: respeta estrictamente `trade_volume_lots` (ej. 0.02 lotes) validado contra las especificaciones del símbolo (`volume_min`, `volume_step`, `volume_max`).
  - En modo `paper`: permite dimensionamiento por riesgo monetario (`risk_budget / loss_per_lot`) o lote fijo si está configurado.
  - Verifica el techo de pérdida inicial máxima (`max_initial_loss_usd`). Si la distancia al SL excede este valor, acorta el SL o aborta la entrada para evitar un SL menor al spread.
- **Ejecución Broker vs Simulación:**
  - Modo `real`: envía órdenes MT5 directas mediante `client.create_market_buy` o `client.create_market_sell` pasando parámetros obligatorios de SL y TP (`params={"sl": sl_price, "tp": tp_price}`). Luego invoca `client.modify_position_stops` para sincronizar.
  - Modo `paper`: deduce margen y comisiones de `state.paper_balance_usdt`, actualiza `state.wallet_total_usdt` y persiste la posición con `entry_order_id = "paper-experiment:{setup}"`.
- **Cierre de Posiciones (`close_position_quantity`):**
  - Cierra volumen en MT5 con `reduceOnly = True` para CFDs / Forex / Cripto.
  - Obtiene el PnL realizado directamente del deal del broker (`order.get("pnl")` o `get_position_realized_pnl`).
  - Libera el margen y aplica el cooldown por ganancia (`post_profit_cooldown_minutes`) o pérdida (`loss_reentry_cooldown_minutes`).
  - Llama al callback `_record_trade_outcome` para aprendizaje adaptativo en RAG memory.

### 3.4. `PortfolioSignalCoordinator` (`backend/risk/signal_coordinator.py`)
- **Propósito:** Evita que múltiples hilos de símbolos envíen órdenes en cascada simultáneamente desbalanceando la cuenta.
- **Funcionamiento:**
  - Recibe señales candidatas durante una ventana de sincronización de `ranking_window_seconds` (default 3.0 segundos).
  - Cada símbolo aporta su score técnico más un bono de prioridad (`portfolio_priority_bonus`).
  - Un hilo `threading.Condition` bloquea hasta que todos los símbolos aporten o expire el tiempo límite.
  - Selecciona a los ganadores (por defecto `max_winners = 1`) ordenados descendentemente por score.
  - Los símbolos que no ganan la ronda reciben el rechazo: `"ranking global: señal superior en {winner}"`.

### 3.5. `AccountRuntime` y `AccountState` (`backend/risk/risk.py`)
- **Reserva Atómica de Slots:**
  - Controla el límite de posiciones simultáneas (`max_simultaneous_positions`).
  - Método `reserve_portfolio_entry(open_positions, maximum, score, ...)`:
    - Primer slot: score base.
    - Segundo slot: exige `second_position_min_score` y que la primera posición tenga break-even o esté protegida si `second_position_requires_protected` está activo.
    - Tercer slot: exige `third_position_min_score` y protección de las anteriores.
  - `pending_entries` garantiza que dos hilos no reserven el mismo slot al mismo tiempo antes de que la orden se grabe en la base de datos.

---

## 4. Ingesta de Datos y Gestión Multitemporal

### 4.1. Conector MT5 (`ExchangeClient.fetch_ohlcv`)
El cliente mapea las cadenas de temporalidad a las constantes nativas de MetaTrader 5:
- `"1m"` $\rightarrow$ `mt5.TIMEFRAME_M1`
- `"5m"` $\rightarrow$ `mt5.TIMEFRAME_M5`
- `"15m"` $\rightarrow$ `mt5.TIMEFRAME_M15`
- `"30m"` $\rightarrow$ `mt5.TIMEFRAME_M30`
- `"1h"` $\rightarrow$ `mt5.TIMEFRAME_H1`
- `"4h"` $\rightarrow$ `mt5.TIMEFRAME_H4`
- `"1d"` $\rightarrow$ `mt5.TIMEFRAME_D1`

La llamada utiliza `mt5.copy_rates_from_pos(symbol, tf, pos, limit)` con protección de mutex `threading.RLock`:
- `pos = 0` cuando `include_current = True` (incluye la vela viva en formación).
- `pos = 1` cuando `include_current = False` (únicamente velas cerradas).

### 4.2. Estado Actual de la Caché Multitemporal
Actualmente en `AccountTrader._get_market_context`:
```python
for timeframe, prefix in [("5m", "5m"), ("15m", "15m"), ("1h", "1h"), ("4h", "4h")]:
    raw = self.client.fetch_ohlcv(self.symbol, timeframe, limit=120, include_current=False)
    if raw:
        df = add_indicators(build_dataframe(raw))
        context.update(build_closed_timeframe_context(df, prefix))
```
- **Problema Detectado:** Los `df` de 5m, 15m y 1h son procesados efímeramente y luego descartados. Sólo se guardan en `market_context` variables agregadas como `trend_1h_aligned`, `rsi_15m`, `m5_bos_long`.
- **Impacto para los 4 Setups:**
  - Setup 1 necesita el OHLCV de H1 para calcular las mechas relativas del martillo y las 12 velas M5 internas para verificar el barrido, BOS y FVG.
  - Setup 2 necesita la serie H1 para detectar la vela grande de ruptura y las velas M5 para evaluar el testeo del 50%.
  - Setup 3 necesita el tramo de velas (M15 o H1) para calcular el Volume Profile continuo y la distribución en bins de precio.
  - Setup 4 necesita la serie M15 para identificar los desbalances de apertura y cierre entre cuerpos consecutivos.

### 4.3. Solución Arquitectónica Recomendada (Frame Cache Provider)
Incorporar en `AccountTrader` un diccionario estructurado de DataFrames multitemporales cacheados:
```python
self.timeframe_dataframes: dict[str, pd.DataFrame] = {}
```
Actualizado en cada ciclo de `_get_market_context` (con su TTL de 20s o refresco de vela):
- `self.timeframe_dataframes["5m"]`
- `self.timeframe_dataframes["15m"]`
- `self.timeframe_dataframes["1h"]`

Esto permite que los detectores matemáticos de los setups reciban directamente los DataFrames completos ya enriquecidos con `add_indicators`.

---

## 5. Flujo de Registro de Estrategias y Dispersión de Señales

En `AccountTrader._evaluate_signals`, el orden jerárquico de decisión se estructura de la siguiente manera:

```text
_evaluate_signals()
  │
  ├── 1. Cooldown & Pause Check (Verifica pausa del usuario y cooldowns de pérdidas)
  │
  ├── 2. Experiment Mode (Bypass activo para PAPER experimental)
  │      └── fuse_experiment_signals(...)
  │
  ├── 3. Estrategias Operativas Reales (Jerarquía de Prioridad):
  │      ├── [PRIORIDAD MÁXIMA] Nuevos Setups Institucionales (Módulos 1 y 2)
  │      │     ├── Setup 1: Martillo H1 + Micro M5 (Sweep + BOS + FVG)
  │      │     ├── Setup 2: 50% Vela Institucional H1 + Disparador M5
  │      │     ├── Setup 3: Fixed Range Volume Profile + POC dinámico
  │      │     └── Setup 4: Volume Imbalance M15 de cuerpos
  │      │
  │      ├── [PRIORIDAD 2] SMC FVG Fibonacci (detect_smc_fvg_fib_setup)
  │      ├── [PRIORIDAD 3] Estrategia Modular de Mercado (MarketStrategyRegistry)
  │      └── [FALLBACK] MomentumStrategy (should_buy / should_short)
  │
  ├── 4. Filtros de Inteligencia & Validación:
  │      ├── Machine Learning Filter (EntryQualityModel.evaluate)
  │      ├── Memoria RAG Adaptativa (RAGMemoryEngine.query_similarity)
  │      ├── Validaciones de Mercado (spread_pct <= spread_limit_pct, slippage_pct)
  │      └── Filtro de Sesión y Noticias (news_snapshot)
  │
  ├── 5. Coordinación Global de Cartera (PortfolioSignalCoordinator.submit)
  │      └── Ranking multi-par durante ventana de 3 segundos
  │
  ├── 6. Reserva Atómica de Slot (AccountRuntime.reserve_portfolio_entry)
  │
  └── 7. Despacho y Ejecución (OrderExecutor.execute_entry)
         ├── Sizing milimétrico por pérdida al SL
         ├── Envío a MT5 con SL/TP fijados o actualización de ledger PAPER
         └── Registro de auditoría y notificación Telegram
```

---

## 6. Estado de Pruebas e Infraestructura de QA

### 6.1. Diagnóstico Actual
1. **Entorno Python (`.venv`):**
   - Python 3.12 con dependencias operativas instaladas (`pandas`, `numpy`, `metatrader5`, `scikit-learn`, `requests`, `websockets`, etc.).
   - `pytest` **no está instalado actualmente** en el entorno (`No module named pytest`).
   - El módulo estándar `unittest` de Python está 100% operativo y funcional de manera inmediata.
2. **Historial de Pruebas:**
   - La carpeta previa de tests fue eliminada del proyecto el 2026-09-05. No existen archivos de test residuales en el repositorio.
3. **Frontend (`frontend/`):**
   - `npm run build` compila sin errores TypeScript (`tsc && vite build`) en 2.52 segundos hacia `web/`.

### 6.2. Estrategia de Pruebas para los 4 Setups
- Debe crearse un directorio dedicado `tests/` con subdirectorios:
  - `tests/unit/`: pruebas unitarias de cálculo puro y detección de setups.
  - `tests/integration/`: pruebas de flujo completo (trader, position_evaluator, order_executor).
  - `tests/fixtures/`: generadores de velas sintéticas con geometrías perfectas (martillos exactos, expansiones del 75%, huecos de volumen limpios, distribuciones de volumen conocidas).
- **Comando de Ejecución Unificado:**
  ```powershell
  .venv\Scripts\python -m unittest discover -s tests -p "test_*.py"
  ```
  *(Si el orquestador/implementador instala `pytest`, `python -m pytest tests/` correrá los mismos tests idénticamente).*

---

## 7. Blueprint de Integración para los 5 Módulos

Alineado rigurosamente con la directiva del usuario recibida el 2026-09-08:

### 7.1. MÓDULO 1: Estructuras Price Action
**Alcance:**
- **Setup 1:** Martillo H1 / Mecha Larga con Microestructura M5 (Barrido + BOS + FVG).
- **Setup 2:** Mitad de Vela Institucional H1 (50% Equilibrium) con Disparador M5.
- **Ubicación de Código Sugerida:** `backend/signals/institutional_price_action.py`.
- **Contrato de Interfaz:**
  ```python
  def detect_hammer_m5_fvg_setup(
      df_h1: pd.DataFrame,
      df_m5: pd.DataFrame,
      current_price: float,
  ) -> InstitutionalSetupResult | None:
      ...
  
  def detect_h1_equilibrium_50_setup(
      df_h1: pd.DataFrame,
      df_m5: pd.DataFrame,
      current_price: float,
  ) -> InstitutionalSetupResult | None:
      ...
  ```
- **Reglas Matemáticas Exactas:**
  - *Setup 1 (Martillo):* Mecha inferior $\ge 0.55 \times \text{rango total}$ y cuerpo $\le 0.35 \times \text{rango}$ en H1. En M5: swing previo barrido por mecha (`sweep_low`), rompimiento del máximo del barrido (`bos_high`), y desbalance entre vela 1 y 3 (`low[3] > high[1]`). Entrada al retest del FVG, SL en `sweep_low`.
  - *Setup 2 (50% Equilibrium):* Vela de gran cuerpo en H1 ($\text{cuerpo} / \text{rango} \ge 0.70$) que supera swing previo. Nivel $50\% = \frac{\text{high} + \text{low}}{2}$. Gatillo en M5: toque del nivel y cierre de cuerpo al lado favorable (`close > 50%` para LONG). Invalidador: cierre de cuerpo de cualquier vela M5 en contra (`close < 50%` para LONG). SL en el extremo de la vela H1 (`low_h1`).

### 7.2. MÓDULO 2: Volumen y Desbalances
**Alcance:**
- **Setup 3:** Perfil de Volumen de Rango Fijo y Punto de Control (POC).
- **Setup 4:** Volume Imbalance M15 (Desbalance de Cuerpos).
- **Ubicación de Código Sugerida:** `backend/signals/institutional_volume.py`.
- **Contrato de Interfaz:**
  ```python
  def calculate_fixed_range_volume_profile(
      df: pd.DataFrame,
      start_idx: int | None = None,
      end_idx: int | None = None,
      num_bins: int = 50,
  ) -> tuple[float, list[dict[str, float]]]:
      """Retorna (poc_price, profile_bins)."""
      ...
  
  def detect_volume_profile_poc_setup(
      df_swing: pd.DataFrame,
      df_m5: pd.DataFrame,
      current_price: float,
  ) -> InstitutionalSetupResult | None:
      ...
  
  def detect_m15_volume_imbalance_setup(
      df_m15: pd.DataFrame,
      current_price: float,
  ) -> InstitutionalSetupResult | None:
      ...
  ```
- **Reglas Matemáticas Exactas:**
  - *Setup 3 (POC):* Identificar el tramo swing activo. Acumular volumen por rango de precios en 50-70 bins. `POC` = precio del bin con mayor volumen. Gatillo: tras tocar la franja del POC, esperar vela M5 que cierre con cuerpo a favor del rebote. SL en la mecha de la vela gatillo. Invalidador: vela que cierre con cuerpo al otro lado del POC.
  - *Setup 4 (Volume Imbalance M15):* Dos velas M15 consecutivas donde los cuerpos no se tocan (`open[i] > close[i-1]` para LONG; `open[i] < close[i-1]` para SHORT). Franja delimitada por `[min(close[i-1], open[i]), max(close[i-1], open[i])]`. Entrada al retest cuando una vela M15/M5 vuelve a cerrar fuera del espacio a favor de la tendencia. SL detrás del cuerpo que abrió el espacio.

### 7.3. MÓDULO 3: Integración de Ejecución y Pipeline
**Alcance:**
- Integrar la invocación de los 4 setups en `backend/services/trader.py` (`_evaluate_signals`).
- Asignar `decision.stop_loss_price` y `decision.take_profit_price` para que `OrderExecutor.execute_entry` aplique el Stop Loss milimétrico exacto y calcule el lote por riesgo monetario.
- Exponer el estado vivo de los setups en `latest_snapshot["institutional_setups"]` para telemetría.
- Actualizar `position_evaluator.py` para asegurar que las órdenes de setups institucionales respeten la invalidación activa y la protección por mecha.

### 7.4. MÓDULO 4: Frontend y Visualizador Web
**Alcance:**
- **Endpoints:** `/api/market` expone `snapshot.institutional_setups`.
- **Tipos TypeScript:** Extender `frontend/src/types/market.types.ts` con interfaces para zonas, niveles 50%, POC y estados.
- **Componente Canvas:** Modificar `frontend/src/components/Chart/CandleChart.tsx`:
  1. Renderizar franjas rectangulares semitransparentes para FVG y Volume Imbalance con bordes coloreados (verde esmeralda / rojo carmesí).
  2. Renderizar línea horizontal discontinua para el 50% de la vela institucional H1 con etiqueta de precio.
  3. Renderizar línea continua de POC con barra indicadora de volumen relativo a la derecha.
  4. Renderizar insignias de estado interactivo: `"Esperando Retesteo"`, `"Gatillo Confirmado"`, `"Idea Muerta/Invalidada"`.
- **Compilación:** Ejecutar `npm run build` en `frontend/` y verificar generación en `web/`.

### 7.5. MÓDULO 5: QA y Pruebas Unitarias de Precisión
**Alcance:**
- Creación de suite en `tests/`:
  - `tests/unit/test_setup_1_hammer_fvg.py`: verificación de detección de martillo, barrido M5, BOS y FVG.
  - `tests/unit/test_setup_2_equilibrium_50.py`: verificación matemática de nivel 50%, invalidación por cierre opuesto y ratio 2:1.
  - `tests/unit/test_setup_3_volume_profile_poc.py`: verificación de cálculo de bins de volumen, identificación de POC y gatillo de rebote.
  - `tests/unit/test_setup_4_volume_imbalance.py`: verificación de gaps de cuerpo en M15, retesteo y asignación de SL.
  - `tests/integration/test_execution_integration.py`: verificación de propagación de SL/TP a `OrderExecutor` y `position_evaluator.py`.

---

## 8. Conclusión de Factibilidad

El sistema cuenta con una arquitectura excepcionalmente modular y robusta. La separación de responsabilidades entre ingestión de datos, análisis técnico, dimensionamiento y ejecución broker/paper permite integrar los 4 setups institucionales de forma limpia, sin romper la compatibilidad con MetaTrader 5 ni alterar la estabilidad del trading en vivo.
