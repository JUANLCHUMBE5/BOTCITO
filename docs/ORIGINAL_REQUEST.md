# Original User Request

## 2026-09-08T00:09:29Z

Desplegar 2 agentes backend expertos en trading y 1 frontend para visualizar en la web del sistema lo que se está formando.

Implementar un motor integral de trading institucional compuesto por 4 setups especializados multitemporalmente (H1, M15, M5) junto con su visualización interactiva en tiempo real en la interfaz web existente del sistema.

Working directory: c:\Users\leonc\OneDrive\Documentos\Playground\xrp-trading-bot
Integrity mode: development

## Requirements

### R1. Backend Trading Setup 1: Martillo H1 / Mecha Larga con Microestructura M5 (Barrido + BOS + Hueco/FVG)
- **Detección H1:** Identificar el cierre de velas con mecha larga extrema (martillo/pinbar) en H1. Mecha inferior larga activa búsqueda de LONG; mecha superior larga activa búsqueda de SHORT.
- **Microestructura M5:** Dentro de esa vela H1, verificar en M5:
  1. Barrido previo del mínimo anterior (LONG) o máximo anterior (SHORT).
  2. Impulso fuerte que rompe el máximo/mínimo de ese barrido (BOS interno).
  3. Existencia de hueco (Fair Value Gap / Desbalance) entre las dos velas de confirmación.
- **Entrada y Gestión:** Entrada límite en el borde del hueco al regreso del precio. Stop Loss estricto debajo/encima de la mecha del barrido.

### R2. Backend Trading Setup 2: Mitad de Vela Institucional H1 (50% Equilibrium) con Disparador M5
- **Detección H1:** Identificar velas de ruptura de gran tamaño (casi todo cuerpo) que se llevaron un máximo/mínimo anterior en H1.
- **Cálculo de Nivel:** Calcular exactamente el 50% del rango total de la vela (máximo a mínimo) y proyectar el nivel a la derecha como soporte/resistencia institucional.
- **Disparador M5:** Esperar retroceso al 50%. La entrada se activa únicamente cuando una vela de 5 minutos toca la línea del 50% y cierra con cuerpo arriba (para LONG) o abajo (para SHORT).
- **Invalidador:** Si una vela M5 cierra con cuerpo más allá del 50% (en contra), el setup se invalida de inmediato.
- **Objetivos:** Ratio 2:1 hasta el último swing extremo. Stop Loss debajo de la mecha de la vela grande H1.

### R3. Backend Trading Setup 3: Perfil de Volumen de Rango Fijo y Punto de Control (POC)
- **Cálculo:** Calcular el perfil de volumen acumulado por precio (Volume Profile) desde el mínimo reciente al máximo reciente del tramo activo.
- **Línea POC:** Identificar el precio con mayor volumen transaccionado (Point of Control) como imán y soporte/resistencia dinámica.
- **Disparador:** No entrar al toque pasivo; esperar que una vela cierre con cuerpo a favor del rebote por encima del POC (LONG) o por debajo del POC (SHORT).
- **Objetivo y Stop:** Objetivo en el extremo del tramo; Stop Loss ceñido detrás de la mecha de la vela gatillo. Si una vela cierra con cuerpo al otro lado del POC, la idea se cancela.

### R4. Backend Trading Setup 4: Volume Imbalance M15 (Desbalance de Cuerpos)
- **Detección M15:** Identificar dos velas consecutivas donde los cuerpos no se tocan (la apertura de la segunda abre separada del cierre de la primera dejando un hueco de cuerpos, aunque las mechas se crucen).
- **Disparador:** Delimitar la franja entre el cierre de la primera y la apertura de la segunda. Esperar retesteo y una vela que vuelva a cerrar fuera del espacio a favor de la tendencia.
- **Gestión:** Stop Loss detrás del cuerpo que abrió el espacio; Take Profit en el último máximo/mínimo del impulso.

### R5. Frontend Visualización en Tiempo Real en la Web del Sistema
- **Panel / Overlay en Gráfico:** Extender la aplicación web existente (`web/` / `frontend/`) para proyectar visualmente en tiempo real:
  1. Franjas y bordes de FVG y Volume Imbalance activos.
  2. La línea de equilibrio del 50% de las velas institucionales H1.
  3. La línea del POC (Point of Control) del tramo actual con su barra de volumen relativa.
  4. Indicadores de estado en vivo del setup ("Esperando Retesteo", "Gatillo Confirmado", "Idea Muerta/Invalidada").

## Acceptance Criteria

### Precisión Algorítmica y Gestión de Riesgo
- [ ] Los 4 setups están implementados y cubiertos por pruebas unitarias automatizadas con series de datos sintéticos y reales verificando cálculo de niveles exactos (50%, POC, FVG, Volume Imbalance).
- [ ] Toda orden emitida contiene Stop Loss milimétrico asignado en base a la regla de mecha del setup y Take Profit proyectado.
- [ ] Las condiciones de invalidación ("idea muerta") abortan la señal o cierran preventivamente antes de asumir pérdidas mayores.

### Conectividad y Ejecución en Vivo
- [ ] El bot conecta los setups al pipeline de ejecución (`trader.py` / `position_evaluator.py`) respetando la prioridad y el modo de cuenta.
- [ ] El endpoint de snapshot / websocket del backend expone los niveles visuales y el estado de los setups para el frontend.

### Interfaz de Usuario
- [ ] La interfaz web muestra claramente las zonas de los 4 setups activos en el par seleccionado sin ralentizar el renderizado de velas.

## Follow-up — 2026-09-08T00:12:58Z

INSTRUCCIÓN PRIORITARIA DEL USUARIO:
"2 AGENTES MÁS PARA QUE AYUDEN A TERMINAR RÁPIDO, QUE REPARTA POR MÓDULOS"

Por favor, escala el equipo de inmediato desplegando 2 agentes especialistas adicionales y particiona el trabajo de forma modular e independiente para acelerar la entrega:

1. MÓDULO 1: Estructuras Price Action (Setup 1: Martillo H1 + Micro M5 FVG; Setup 2: 50% Vela Institucional H1).
2. MÓDULO 2: Volumen y Desbalances (Setup 3: Perfil de Volumen Rango Fijo / POC dinámico; Setup 4: Volume Imbalance M15 de cuerpos).
3. MÓDULO 3: Integración de Ejecución y Pipeline (trader.py, position_evaluator.py, gestión de SL mechas y TP en vivo).
4. MÓDULO 4: Frontend y Visualizador Web (Overlays en React/Vite: líneas 50%, franjas FVG/Volume Imbalance, POC en vivo y estados).
5. MÓDULO 5: QA y Pruebas Unitarias de Precisión (Tests matemáticos rigurosos de cada nivel y no-regresión).

Procede a asignar los subagentes y coordinar la ejecución en paralelo para finalizar con máxima velocidad.

## Follow-up — 2026-09-08T00:22:47Z

INSTRUCCIÓN CRÍTICA DEL USUARIO (/boost):
"QUE NO HAGAN PRUEBAS TEST, TODO DE FRENTE AL CÓDIGO"

Directiva inmediata para el Orquestador y todos los agentes:
1. CANCELAR/OMITIR la creación o ejecución de archivos de test aislados.
2. Reasignar a worker_m5_qa para asistir directamente en la integración del código de producción.
3. Escribir TODO de frente en los archivos reales del sistema:
   - `backend/signals/institutional_price_action.py` (Setups 1 y 2)
   - `backend/signals/institutional_volume.py` (Setups 3 y 4)
   - `backend/services/trader.py` (Lógica de disparo en vivo, SL en mecha y TP confluente)
   - `backend/services/position_evaluator.py` (Gestión de SL/TP y salidas por invalidación)
   - `backend/controllers/web_server.py` (Endpoint / WebSocket de zonas y niveles)
   - `frontend/src/` (Componentes y overlays de dibujo en el gráfico web) y compilar con `npm run build`.

Todos los esfuerzos van 100% al código real en vivo para terminar de inmediato. Proceder ahora.

## Follow-up — 2026-09-08T01:36:39Z

Independizar la ejecución de cada mercado en sus respectivos módulos de trading (forex, energy, crypto, indices), eliminando la intercepción global que provocaba falsas entradas y stops dentro del spread en Forex y Petróleo, manteniendo el Oro (gold) 100% intacto y ganando.

Working directory: c:\Users\leonc\OneDrive\Documentos\Playground\xrp-trading-bot
Integrity mode: development

DIRECTIVAS OBLIGATORIAS:
- SIN PRUEBAS TEST: CERO archivos de prueba en tests/. Todo de frente al código de producción.
- SIN AUDITORÍA FINAL BLOQUEANTE: Entrega directa y rápida.
- EL ORO (gold/strategy.py, gold/risk_profile.py) NO SE TOCA. Se mantiene 100% intacto como está funcionando actualmente.

Módulos a intervenir directamente:
1. backend/services/trader.py: Restringir detect_smc_fvg_fib_setup para que SOLO se aplique si el símbolo es Oro. Para los demás mercados, dar prioridad soberana a self.market_strategy.analyze_market().
2. backend/modules/forex/strategy.py y risk_profile.py: Exigir alineación de tendencia HTF, filtro contra caídas libres y Stop Loss mínimo de 15 pips (0.150 en JPY, 0.0015 en EUR) para jamás tocar el spread.
3. backend/modules/energy/strategy.py y risk_profile.py: Evitar whipsaws de 10 minutos, exigir rango de 20 periodos y stop holgado de mínimo $0.35 para absorber el spread de USOIL.
4. backend/modules/crypto y backend/modules/indices: Mantener parámetros limpios.

## Follow-up — 2026-09-08T01:41:26Z

DIRECTIVA DEL USUARIO VIGENTE:
- CERO pruebas test en tests/.
- NO ejecutar auditoría final bloqueante (omitir victory auditor para no demorar).
- Entrega directa al código de producción manteniendo el Oro 100% intacto.
- Finalizar el ciclo en cuanto los workers completen su intervención en trader.py, forex, energy, crypto e indices.

## Follow-up — 2026-09-08T02:28:03Z

Implementar la corrección matemática de PnL para pares JPY (evitando bugs de conversión yen-dólar), habilitar múltiples entradas por activo (3 a 4 posiciones por mercado) y hedging simultáneo, respetando el límite global estricto de 8 operaciones totales en la cuenta y manteniendo el Oro intacto.

Working directory: c:\Users\leonc\OneDrive\Documentos\Playground\xrp-trading-bot
Integrity mode: development

## Requirements

### R1. Corrección Matemática de PnL en Pares JPY (USDJPYm)
- En backend/risk/risk.py (calculate_position_metrics), backend/services/position_evaluator.py y backend/controllers/web_server.py:
  - En pares donde la divisa de cotización es JPY (ej. USDJPYm), el resultado de (entry - current) * quantity * contract_size viene en Yenes japoneses. Convertir siempre a USD dividiendo entre current_price.
  - Evitar que 240 JPY se muestren en el dashboard web como +$240.00 USD (la ganancia real comprobada es de +$2.16 USD cuando cerró en MT5).
  - Corregir el cálculo de favorable_peak_pnl_usd para que las protecciones automáticas de break-even y profit lock evalúen dólares reales y no yenes.

### R2. Soporte de Multi-Posiciones en Base de Datos y Almacenamiento
- En backend/storage/db_schema.py y PostgreSQL/SQLite:
  - Eliminar la restricción UNIQUE (account_name, symbol) en la tabla positions para permitir múltiples posiciones abiertas del mismo símbolo.
  - Asegurar unicidad o indexación por (account_name, entry_order_id) o ticket de orden MT5.
  - En backend/storage/storage.py:
    - Actualizar upsert_position para manejar conflictos por ticket/order_id en lugar de solo por símbolo.
    - Implementar get_open_positions_for_symbol(account_name, symbol) y optimizar get_open_positions(account_name) para retornar todas las posiciones activas reales.

### R3. Multi-Entradas por Mercado (3 a 4 Operaciones) y Hedging Bidireccional
- En backend/services/trader.py:
  - Eliminar el bloqueo if position is not None: que saltaba _evaluate_signals cuando ya existía una posición previa.
  - Gestionar todas las posiciones abiertas del símbolo en el ciclo (for pos in open_positions:).
  - Permitir que si un mercado (ej. Bitcoin, Oro, etc.) tiene buen momentum y señales de alta probabilidad, pueda abrir 2, 3 o 4 operaciones.
  - Permitir cobertura bidireccional (hedging): si el mercado presenta una oportunidad de scalping en dirección contraria a una macro posición protegida, permitir la entrada sin bloquear ni forzar el cierre de la opuesta.

### R4. Techo Global Inviolable de 8 Operaciones Máximas en la Cuenta
- En backend/risk/risk.py (reserve_portfolio_entry):
  - Controlar de forma estricta que la suma total de posiciones abiertas en todos los mercados no supere jamás las 8 operaciones: occupied = open_positions + pending_entries < 8.
  - Si ya hay 8 operaciones abiertas en la cuenta, se rechaza cualquier nueva entrada hasta que se libere un slot.
  - Flexibilizar las condiciones de second_requires_protected para no bloquear entradas de alta convicción dentro del límite de 8.

### R5. Preservación del Oro e Integridad de Producción
- Mantener las reglas y estrategias de backend/modules/gold/ 100% intactas.
- Todas las operaciones con volumen base configurado en 0.02 lotes.
- CERO archivos en carpetas de tests/. Todo directamente en código de producción.

## Acceptance Criteria
- [ ] El PnL flotante de USDJPYm en el dashboard web y logs muestra dólares reales exactos (ej. +$1.50 a +$2.50 USD), concordando con los resultados de MT5.
- [ ] La base de datos y el motor permiten registrar y gestionar más de 1 posición simultánea para un mismo activo sin colisiones ni sobreescrituras.
- [ ] El bot permite abrir hasta 3-4 operaciones en un activo si el momentum es favorable, pero frena en seco al alcanzar el límite global de 8 operaciones totales en la cuenta.
- [ ] Los procesos del bot inician limpios y enlazados a MT5 Exness sin errores de sintaxis o importación.
