# Handoff Report — orchestrator_2

## 1. Observation
- **Mission**: Independizar la ejecución de cada mercado en sus respectivos módulos de trading (Forex, Energy, Crypto, Indices), eliminando la intercepción global que provocaba falsas entradas y stops dentro del spread en Forex y Petróleo, manteniendo el Oro (gold) 100% intacto y ganando.
- **Directivas Obligatorias**:
  1. SIN PRUEBAS TEST: Cero archivos de prueba en `tests/`. Todo directo al código de producción.
  2. SIN AUDITORÍA FINAL BLOQUEANTE: Entrega directa y rápida.
  3. EL ORO (`backend/modules/gold/strategy.py`, `backend/modules/gold/risk_profile.py`) NO SE TOCA: 100% intacto.
- **Estado Previo**:
  - En `backend/services/trader.py`, `setup_tracker.get_best_trigger_setup()` y `detect_smc_fvg_fib_setup()` interceptaban globalmente la toma de decisiones para todos los símbolos antes de invocar las estrategias modulares.
  - El fallback en `trader.py` delegaba a `MomentumStrategy` (`should_buy/should_short`) cuando una estrategia modular decidía `HOLD`, forzando operaciones no deseadas.
  - En `backend/modules/forex/`, faltaba alineación estricta HTF (H1/M15), no existía filtro contra caídas libres / spikes, y no se garantizaba un suelo de Stop Loss de 15 pips para protegerse de los spreads de MT5.
  - En `backend/modules/energy/`, USOIL sufría de whipsaws en marcos de 10 minutos, no exigía consolidación de 20 periodos, y el stop loss podía quedar expuesto al spread de brokers CFD.
  - En `backend/modules/crypto/` e `indices/`, los parámetros carecían de distancias mínimas calibradas por símbolo (XRP, BTC, US30, SPX500, NAS100).

## 2. Logic Chain & Implementations
Cuatro trabajadores especialistas independientes intervinieron de forma paralela y exclusiva en sus respectivos módulos de producción:

1. **M1: Desacoplamiento de Pipeline en `backend/services/trader.py` (`worker_trader_1`)**:
   - Se restringió `detect_smc_fvg_fib_setup` y la intercepción de setups institucionales confirmados (`setup_tracker.get_best_trigger_setup()`) para que apliquen **ÚNICA Y EXCLUSIVAMENTE** a símbolos de Oro (`XAU`, `GOLD`, o `category == MarketCategory.GOLD`).
   - Para Forex, Petróleo, Crypto e Índices, se estableció **prioridad soberana absoluta** a `self.market_strategy.analyze_market()`.
   - Se eliminó el fallback forzado a `MomentumStrategy` cuando la modular devuelve `HOLD`, garantizando que no se abran operaciones erráticas.
   - Se generalizó `market_strategy.evaluate_exit()` para que todos los módulos gestionen sus salidas particulares (rollover diario en Forex, cierres de sesión en Petróleo, etc.).

2. **M2: Blindaje de Forex en `backend/modules/forex/` (`worker_forex_1`)**:
   - `backend/modules/forex/strategy.py`:
     - Alineación estricta de tendencia HTF (H1 / M15) mediante EMAs y estructura mayor, con veto direccional absoluto contra-tendencia.
     - Filtro contra caídas libres (`_check_adverse_impulse_or_freefall`): bloquea compras ante caídas vivas `>= 1.2x ATR`, velas rojas de ruptura `>= 1.5x ATR`, o cascadas bajistas. Bloquea ventas ante impulsos parabólicos verticales hacia arriba.
   - `backend/modules/forex/risk_profile.py`:
     - Parámetro `MIN_SL_PIPS = 15.0`.
     - Funciones `get_pip_unit(symbol)` (0.01 en pares JPY, 0.0001 en estándar) y `get_min_stop_distance(symbol, min_pips=15.0)`.
     - Stop Loss garantizado de mínimo 15 pips (0.150 en USDJPY, 0.00150 en EURUSD), blindando las órdenes contra el spread del broker MT5.

3. **M3: Blindaje de Petróleo en `backend/modules/energy/` (`worker_energy_1`)**:
   - `backend/modules/energy/strategy.py`:
     - Rango de consolidación de mínimo 20 períodos con oscilación balanceada antes de validar cualquier ruptura o continuación.
     - Filtro anti-whipsaw de 10 minutos (bloqueo por alternancia caótica `>= 4` giros en 6 velas y giros violentos `> 1.8 ATR` en 3 velas).
     - Confirmación estricta de vela de ruptura (cuerpo direccional, mecha de rechazo `<= 35%`, cierre en el 40% extremo).
     - Stop Loss con suelo garantizado de mínimo $0.35 por barril (`min_oil_distance = max(0.35, ...)`).
   - `backend/modules/energy/risk_profile.py`:
     - `MIN_STOP_DISTANCE_USD = 0.35`, `min_stop_distance_points = 35.0`, `loss_cooldown_minutes = 10.0`.

4. **M4: Calibración de Crypto e Índices (`worker_crypto_indices_1`)**:
   - `backend/modules/crypto/`: Parámetros dedicados para XRP (`sl_pct = 0.80%`, distancia mínima `$0.0150`, max spread `0.15%`), BTC (`sl_pct = 0.45%`, distancia mínima `$60.0`), confluencia HTF (15m/1h) y garantía de distancia mínima en `sl_dist`.
   - `backend/modules/indices/`: Parámetros individuales para US30 (`min_stop = 60.0 pts`, `sl_pct = 0.22%`), SPX500 (`min_stop = 12.0 pts`), NAS100 (`min_stop = 35.0 pts`) y etiquetado dinámico.

5. **Verificaciones Críticas de Cumplimiento**:
   - **Oro 100% Intacto**: `backend/modules/gold/strategy.py` y `backend/modules/gold/risk_profile.py` no sufrieron alteración alguna.
   - **CERO Pruebas en Tests**: No se crearon archivos en `tests/`.
   - **Sin Auditoría Bloqueante**: Entrega directa inmediata al Sentinel.

## 3. Caveats
- Los entornos de broker MT5 varían en apalancamiento y tamaño de contrato por lote en CFDs; los límites de stop loss en puntos y porcentajes están calibrados para absorber spreads habituales y extremos en brokers estándar.
- Las visualizaciones en frontend de los setups institucionales continúan operando para el gráfico de la web, pero su ejecución está reservada exclusivamente para el Oro.

## 4. Conclusion
Todos los mercados (Forex, Petróleo, Crypto, Índices) ahora cuentan con ejecución soberana, filtros contra caídas libres / whipsaws y stops loss con suelo garantizado fuera del spread del broker. El Oro permanece 100% intacto con su estrategia ganadora.

## 5. Verification Method
- Inspección de `backend/services/trader.py` líneas 866-965 para verificar la partición `is_gold` y soberanía de `market_strategy.analyze_market()`.
- Inspección de `backend/modules/forex/` (`strategy.py` y `risk_profile.py`) para verificar alineación HTF, filtro anti-caídas y 15 pips SL.
- Inspección de `backend/modules/energy/` (`strategy.py` y `risk_profile.py`) para verificar rango 20p, anti-whipsaw y $0.35 SL.
- Comprobación de integridad en `backend/modules/gold/` (intacto, 0 diffs).
