# Auditoría cuantitativa de XAUUSDm

12 de diciembre de 2026 · Copia local con HEAD dc94fbb y cambios previos sin confirmar. Se inspeccionaron archivos de trabajo, sin asumir que coincidan con el ejecutable histórico. Solo lectura de código, registros y bases. Sin conexión operativa a MT5, órdenes, simulaciones ni cambios de configuración.

## Dictamen

**Ninguna de las cuatro operaciones descritas coincide con las posiciones locales.** El historial verificable de oro en la ventana es demo. La cuenta, procedencia y modalidad de la captura quedan sin determinar. Tampoco se puede atribuir su saldo al sistema. El contraste usa la descripción facilitada, sin imagen original ni extracto firmado del bróker.

**La configuración selecciona un conjunto de rutas.** Solo dos de las ocho posiciones abiertas en la ventana UTC llevan la etiqueta BOS/retest. La estrategia puede entrar sin barrido y sin order block. El presupuesto dinámico tampoco garantiza el 1 % del curso. Estos hallazgos no miden rentabilidad.

## Reconstrucción del 7 al 10 de diciembre

PostgreSQL local en 127.0.0.1 puerto 5433, base trading_bot, sesión de consulta de solo lectura. La zona SQL es America/Bogota. Se tomó el instante de apertura con su offset explícito. Para cubrir cierres y desfases también se revisó updated_at desde el día 6 inclusive hasta el 12 exclusivo. Este último campo indica actualización y no acredita por sí solo el instante de cierre.

| Referencia recibida, sin verificar | Contraste con las aperturas locales UTC |
|---|---|
| Compra 9,21, resultado +17 010 | Las cuatro compras son de 0,02 |
| Compra 22,17, resultado +36 380 | Ninguna compra de ese volumen |
| Venta 20,56, resultado −8 141, supuesto SL | Dos ventas de 0,01 y dos de 0,02. Sin cierre atribuible a ese SL |
| Venta 31,12, resultado +29 283 | Ninguna venta de ese volumen |

Las ocho filas de positions son CLOSED, demo, XAUUSDm, cuenta_demo_30usd. En la ventana ampliada por actualización hay 15 filas, todas demo entre 0,01 y 0,02. El sufijo del símbolo por sí solo no prueba ni excluye identidad. El saldo comunicado de 74 035,64 no se pudo validar. Los 26 456 snapshots de oro del 7 al 10 por fecha SQL son demo y su máximo estimated_equity es 179,81. Equity estimada y saldo realizado son magnitudes distintas.

| Día de apertura UTC | Ticket de entrada | Dirección y lotes | setup_name |
|---|---:|---|---|
| 7 | 797902305 | LONG 0,02 | gold_support_rebound_long |
| 7 | 798059960 | LONG 0,02 | gold_wave_exhaustion_long |
| 7 | 799758312 | SHORT 0,01 | zone_bos_retest_m15_short |
| 8 | 800408487 | SHORT 0,01 | zone_bos_retest_m15_short |
| 8 | 802475165 | SHORT 0,02 | gold_ema_pullback_short |
| 9 | 802565612 | SHORT 0,02 | gold_wave_exhaustion_short |
| 9 | 804324400 | LONG 0,02 | gold_wave_exhaustion_long |
| 10 | 806943589 | LONG 0,02 | smc_fvg_fib_long |

Consulta reproducible para las aperturas y para consolidar cierres sin sumar entradas ni equiparar el id interno con el ticket MT5.

~~~sql
SELECT opened_at, entry_order_id, side, initial_quantity, mode, status, setup_name
FROM positions WHERE symbol LIKE 'XAU%'
AND opened_at::timestamptz >= '2026-12-07 00:00+00'
AND opened_at::timestamptz < '2026-12-11 00:00+00'
ORDER BY opened_at::timestamptz;

SELECT account_name, mode, symbol, coalesce(position_id::text,parent_ticket::text) AS ticket,
       count(*) AS cierres, sum(quantity) AS volumen, sum(pnl) AS pnl_registrado
FROM trades WHERE symbol LIKE 'XAU%' AND side LIKE 'CLOSE%'
AND created_at >= '2026-12-06' AND created_at < '2026-12-11'
GROUP BY 1,2,3,4;
~~~

### Cobertura y conciliación

- logs/bot.log.3 hasta bot.log cubren parcialmente el 9, desde 04:31 hasta 18:01 por reloj de log. En bot.log líneas 1811–1816 constan 0,02, ticket 804324400, demo, tendencia fuerte, gold_wave_exhaustion_long y BOS/OB/retest sin evaluar. Líneas 2498–2499 registran ticket 804339198 y PnL LONG +1,93 USD. Es una asociación temporal, sin enlace definitivo por deal. El campo FixedLot también se emite en ramas variables de execution_entry.py y no demuestra lote fijo.
- La primera fila de oro en PostgreSQL trades data del 10 a las 09:05. Hasta el fin de ese día solo aparecen la entrada 806943589 y CLOSE_LONG 806946376, 0,02, pnl −17,26, motivo circuit_breaker, enlazado por position_id y parent_ticket. En positions.id 10 figura realized_pnl cero. No usar ese cero como resultado ni inferir qué interruptor actuó solo del texto. No hay serie íntegra de cierres para estimar expectativa, costes netos o tasa de aciertos.
- En data/prospective_trace.db, prospective_traces para oro con POSITION_OPENED antes del 11 UTC contiene esos dos tickets de apertura en DEMO y un identificador test-only excluido. Ambos tickets carecen de close_deal_id, net_pnl_usd, MAE y MFE. Las decisiones SHADOW no acreditan órdenes. El historial de trades de data/trading_bot.db termina el 3 de octubre, las copias cloud en junio y bot.db está vacío en esa tabla. data/audit/mt5_deals.summary.json fecha el corte del CSV el 3 de octubre UTC.
- Para atribución definitiva faltan historial MT5 del intervalo, servidor y cuenta seudonimizada comunes, moneda, zona horaria, magic, comentarios y tickets de orden, posición y deal. Conciliar todos los parciales, comisiones, swaps y fees. La evidencia local incompleta no excluye otra instancia o cuenta.

## Reglas que se ejecutan

La transcripción local Music/XC/Nuevo Documento de texto (11).txt recomienda el 1 % sobre fondos o balance (líneas 302, 484–489), plantea al menos 1 a 2 (1973, 2447), describe Londres y Nueva York (2310–2327) y combina manipulación de extremos líquidos con bloques de órdenes (3248, 3296). Son referencias para comparar. Faltan definiciones inequívocas de pivote, vigencia, mitigación e invalidación para afirmar equivalencia.

- **Ruta efectiva.** bot/strategy.py, bot/risk.py, bot/indicators.py, bot/zones.py y bot/signals/ reexportan backend/risk y backend/signals. docs/DOCUMENTACION_COMPLETA.md líneas 98 y 468 describe oro en observación. config/settings.json líneas 24, 50 y 275–304 lo habilita en demo. trader_signal_pipeline.py líneas 277–306 deriva a modular ante TREND, TENDENCIA o BAJISTA y en RANGING_CHOP para oro. backend/services/market_entries.py líneas 86–136 evalúa swings sujetos a condiciones y capitulación antes del selector BOS. El nombre configurado no identifica el setup de cada orden.
- **BOS y retesteo.** backend/signals/zone_bos_retest.py combina extremos diarios disponibles, pivotes de dos velas a cada lado en H1 y M15 y niveles de oro cada 25 unidades. Filtra indecisión M5 y compara H1 con EMA20. Sin sesgo definido admite ambos lados en el retesteo. Prueba M15 antes de M5. Sobre hasta 14 barras separa el historial, cuatro posibles cierres de ruptura y la última barra de rechazo. Usa tolerancia de zona 1,25 ATR y retesteo máximo entre 0,70 ATR y 0,06 % del precio. Exige cuerpo direccional o mecha de rechazo y limita extensión. SL estructural con margen y límites de distancia, objetivo nominal 3R para oro. Si falla, admite ruptura M5 por impulso alineada con H1, cuerpo de al menos 0,8 ATR, volumen condicionado a disponibilidad y objetivo 2,2R sin exigir retesteo.
- **SMC e indicadores.** backend/markets/metals/strategy.py líneas 431–434 admite barrido de máximo o mínimo anterior o patrón de fallo de swing con estructura M5. No exige ahí un bloque de órdenes. Hay candidatos de retroceso EMA y agotamiento. signals/indicators.py calcula EMA, ATR, ADX, patrones, régimen y estructura. signals/timeframes.py construye contexto de barras cerradas y liquidez diaria. signals/zones.py puntúa zonas y objetivos de liquidez. signals/confluence.py fusiona señales experimentales y evalúa barridos. Su disponibilidad no impone esas condiciones al detector BOS, que construye sus propios niveles.
- **Sesiones.** backend/markets/base/market_session.py líneas 27, 75–80 y 125–139 clasifica 03:00–16:30 de Nueva York como activa para oro, con Asia y transición en OPEN_SLOW. XAU tiene blocked_utc_hours vacío y existe factor de riesgo lento 0,7. La clasificación no constituye un veto universal fuera de las sesiones del curso.
- **Salidas y riesgo.** backend/risk/strategy.py selecciona apalancamiento, construye y evalúa posiciones. Su stop fijo para oro de 0,002 prevalece sobre la fórmula ATR. execution_entry.py líneas 52–77 conserva inicialmente el stop más distante entre ese piso y el válido de la señal. market_entries.py líneas 24–31 exige recompensa de al menos 2R en las rutas que llaman a esa función. execution_entry.py líneas 337–376 reevalúa el objetivo. Breakeven, trailing y cierres anticipados impiden equiparar R planeado con realizado.
- **Tamaño.** settings.json líneas 102, 142–147, 189–190 y 275–304 habilita dimensionamiento demo, referencia 0,04, mínimo 0,02 y máximo 0,05. La configuración actual no explica retrospectivamente los 0,01. execution_entry.py líneas 382–530 restringe el máximo del bróker, parte de 0,17 como fracción (17 %), ajusta por señal y sesión, con techos del 20 % o 25 % en swing. En la ruta de escalado sin bypass y fuera de previsualización contrasta la pérdida calculada por MT5 con el menor de equity por fracción, 25 USD y presupuesto diario restante, tolerancia 0,05 USD. Son límites, no pérdidas observadas. El 0,01 de default_capital_fraction no garantiza un riesgo del 1 %. En bot.log línea 1816 el riesgo indicado es 15,13 USD frente a equity estimada de 108,75 en el snapshot de 11:21:10, aproximadamente 13,9 %. Es una comparación orientativa entre instantes distintos, no el riesgo exacto al fill.
- **Cartera.** backend/risk/risk.py reserva exposición por cartera, controla enfriamientos y calcula pérdida potencial. En circuit_breaker_reached líneas 248–262 ambos umbrales diarios globales en cero desactivan ese control. Existe además symbol_daily_loss_limit_usd de 15. No se ha demostrado un tope agregado efectivo a partir de ese parámetro.

## Prioridades propuestas, sin aplicar

**P0 · Integridad y exposición**

1. Si se adopta la regla del curso, imponer un único techo final del 1 % del balance verificado por entrada, con tope monetario y presupuesto agregado restante. Recalcular con SL final, tamaño normalizado, costes y deslizamiento estimado. Rechazar si falta valoración o el lote mínimo excede el techo. Probar límites en demo, swing, rutas fijas y escaladas sin enviar órdenes. Ningún multiplicador debe ampliar el techo. Definir y probar por separado el corte diario global.
2. Conciliar tickets con MT5 en modo lectura, separar registros de prueba y alertar ante cierres huérfanos o trazas abiertas discrepantes. Exigir que cada cierre se vincule una sola vez y que el neto coincida con el extracto antes de alimentar aprendizaje o publicar métricas.

**P1 · Especificación y trazabilidad**

3. Separar una variante estricta de la mezcla actual. Formalizar barrido y recuperación del nivel, bloque válido, caducidad, sesiones con zona y horario de verano, barras cerradas y mínimo 2R tras costes. Exigir pruebas negativas sin cada condición e impedir rutas alternativas en la variante estricta.
4. Persistir por decisión versión de código y configuración, modo solicitado y efectivo, setup, condiciones evaluadas, precios previstos y ejecutados, equity y riesgo. Validar que el replay reproduce la decisión sin información futura. Actualizar la documentación de oro.

**P2 · Validación cuantitativa**

5. Una vez conciliados los datos, comparar por separado BOS, impulso, modular y variante estricta en ventanas cronológicas fuera de muestra. Agrupar por posición, separar demo de shadow y reportar número de casos, expectativa neta en R, incertidumbre por bloques temporales, drawdown y MAE/MFE cuando existan precios suficientes. Fijar criterios de aceptación antes de evaluar y descartar conclusiones si la cobertura es insuficiente.

Se consultaron las guías de Notion quant-trading, risk-management y trade-forensics y la página de arquitectura. Los resultados proceden de la copia y datos locales. No se delegó trabajo.