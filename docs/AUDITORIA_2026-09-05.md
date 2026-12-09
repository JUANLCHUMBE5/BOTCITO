# Auditoría de pérdidas — BTC, cuenta demo

## Alcance y corte

Revisión de solo lectura: 13 posiciones BTCUSDTm, desde la entrada del
2026-09-05 a las 13:32 hasta el cierre de las 15:21, hora de Perú.
Fuentes: API local `/api/trades`, `/api/status`, código operativo, logs y
deals/ticks históricos de MetaTrader 5. Cuenta confirmada DEMO en Exness-MT5Trial11.
No se pausó el bot, no se modificaron reglas, no se enviaron órdenes, no se
reentrenó el modelo ni se borraron datos. Solo se creó este informe.
El bot continúa activo: operaciones posteriores quedan fuera de este corte.

## Resultado conciliado

- Saldo de referencia: $13.52. Saldo al corte: $9.36.
- Resultado neto de estas 13 posiciones: **-$4.16 (-30.77% del saldo de referencia)**.
- 5 ganadoras, 8 perdedoras: acierto 38.46%.
- Ganancias acumuladas: $3.05; pérdidas acumuladas: $7.21.
- Ganancia media: $0.61; pérdida media: $0.90125.
- Profit factor: 0.423; resultado medio: -$0.32 por posición.
- El indicador diario marcaba -$4.96 y 14 cierres: incluye un cierre anterior
  de -$0.80, fuera de este tramo. No confundirlo con la pérdida desde $13.52.
- Compras de la ruta alternativa: 3 operaciones, las 3 perdedoras, -$2.76.
- Ventas de la ruta cripto: 10 operaciones, 5 ganadoras y 5 perdedoras, -$1.40.
  Esto no demuestra que comprar sea siempre malo ni que vender sea rentable.

## Operaciones y recorrido favorable observado

El pico es el máximo PnL bruto reconstruido con ticks disponibles entre apertura
y cierre, usando bid para cerrar compras y ask para cerrar ventas. No representa
dinero que necesariamente habría podido realizarse; los ticks pueden no capturar
todos los extremos ni coincidir con las muestras que vio el ciclo del bot.
No se usan precios posteriores al cierre. El neto viene de los deals del broker,
incluyendo comisión, swap y fee (cero en estos deals).

| Posición MT5 | Lado | Duración min | Neto USD | Pico bruto observado USD | Cierre confirmado |
|---|---|---:|---:|---:|---|
| 639120648 | Compra | 1.07 | -0.92 | -0.094 | SL broker |
| 639121542 | Venta | 3.04 | +0.36 | +0.380 | Bot, temporizador |
| 639122676 | Compra | 3.02 | -0.44 | +0.414 | Bot, temporizador |
| 639123652 | Venta | 3.04 | -0.34 | -0.022 | Bot, temporizador |
| 639125479 | Venta | 21.12 | +0.54 | +0.917 | SL en beneficio |
| 639130932 | Compra | 8.73 | -1.40 | +0.196 | SL broker |
| 639137651 | Venta | 1.30 | -1.00 | +0.230 | SL broker |
| 639139442 | Venta | 2.46 | +1.15 | +2.194 | SL en beneficio |
| 639140761 | Venta | 1.56 | -0.95 | +0.628 | SL broker |
| 639141967 | Venta | 2.84 | +0.50 | +0.807 | SL en beneficio |
| 639143110 | Venta | 3.13 | +0.50 | +0.925 | SL en beneficio |
| 639144556 | Venta | 3.89 | -1.00 | +0.479 | SL broker |
| 639146132 | Venta | 5.13 | -1.16 | +0.668 | SL broker |

El spread del primer tick disponible equivalía a aproximadamente $0.20 por
posición con 0.02 lotes. Está implícito en bid/ask y en el resultado: NO restarlo
de nuevo. Es relevante frente a objetivos monetarios pequeños.

## Hallazgos comprobados en el código

### 1. La ruptura cripto no puede activarse en la ruta actual

`backend/services/trader.py` entrega `closed_frame` y su última fila como señal.
`backend/modules/crypto/strategy.py` calcula máximo/mínimo de diez velas incluyendo
esa misma fila. Con OHLC válidos, su cierre no puede superar su propio máximo
ni quedar debajo de su propio mínimo. Las condiciones de ruptura son imposibles
en esta ruta, aunque el setup se llame `crypto_momentum_breakout_short`.
Las diez ventas auditadas recibieron 80 puntos por condiciones EMA/RSI, no por
una ruptura confirmada. El nombre del setup y el score dan una impresión de
confirmación mayor de la que realmente hay; 80 puntos no son 80% de acierto.

### 2. La ruta alternativa puede entrar sin la secuencia zona-reacción-confirmación

Si la estrategia modular devuelve HOLD, el trader usa `MomentumStrategy.should_buy`
o `should_short` salvo en oro. Las tres compras auditadas provienen de esta ruta
(scores 72, 55 y 63). El sistema calcula contexto multitemporal, pero no exige
una confirmación estructural común a todos los caminos de entrada. Sus setups
quedaron vacíos en `experiment_setup`, aunque el texto de algunas entradas nombra
patrones. Eso degrada también la clasificación del leaderboard y de la memoria.

### 3. El pico monetario puede quedar atrasado y omitir la activación del seguro

`backend/services/position_evaluator.py`, `_apply_small_profit_protection`, solo
actualiza `favorable_peak_pnl_usd` al superar el pico guardado más
`profit_peak_improvement_usd` (actualmente $0.20). Ese mismo pico guardado se usa
para activar el seguro BTC desde $0.60.
Reproducción sin órdenes: pico guardado $0.50; nuevo pico observado $0.65;
resultado real de la función: pico guardado $0.50 y `profit_lock_armed=False`.
Es un fallo reproducible: mezcla el máximo absoluto con el umbral utilizado
para detectar estancamiento. Deben ser estados independientes.

Dos ventas alcanzaron aproximadamente +$0.628 y +$0.668 en ticks y terminaron
en -$0.95 y -$1.16, sin actualización SL registrada para esos tickets.
Son casos prioritarios para reproducir con muestras exactas del ciclo. No se
puede atribuir todo ese resultado a este fallo: el muestreo también puede perder picos.

### 4. El riesgo de $1 se calcula antes del fill y no se recalcula después

`backend/execution/execution.py` calcula SL y `potential_loss` antes de enviar la
orden. Después actualiza `entry_price` al fill, pero conserva SL y riesgo estimado.
Caso 639130932: entrada real 79972.51; SL planeado 79912.84; 0.02 lotes con
contrato 1: riesgo al SL aproximadamente $1.1934, no $1. Cierre real 79902.38:
pérdida bruta $1.4026, redondeada por el broker a $1.40. Hay cambio de precio
entre cálculo y entrada, más ejecución adversa respecto al stop.
Caso 639146132: riesgo al fill aproximadamente $1.1468, resultado -$1.16.
Incluso corregido el cálculo, un SL no garantiza un máximo monetario exacto.

### 5. RAG configurado para no influir nunca

`backend/intelligence/rag_memory.py`: `min_samples=20`, `k_neighbors=7`.
Recorta a siete vecinos y luego exige veinte. Por tanto el ajuste queda en cero;
`trader.py` también exige esas veinte muestras para aplicarlo.
Reproducción en memoria con 30 ejemplos coincidentes perdedores: selecciona 7,
delta 0. No aprende a evitar esas entradas con esta configuración.
Registrar desenlaces y recuperar vecinos no equivale a reentrenar el modelo ML.

### 6. Umbral ML de ejecución distinto del artefacto

Modelo cargado: entrenado el 2026-09-02; umbral del artefacto 0.52; configuración
de ejecución 0.35. El código prioriza 0.35. Solo dos de las trece entradas tuvieron
probabilidad ML superior a 0.52; una ganó y la otra perdió.
Subir el umbral no demuestra por sí solo mejora y habría excluido varias ganadoras.
Debe evaluarse por activo, setup, costos y datos no utilizados al entrenar.
No hay reentrenamiento automático en el ciclo principal inspeccionado; carga un
artefacto existente. La red local de pesos aleatorios se usa solo como diagnóstico.

### 7. La nueva salida estructural no sustituye una salida rápida

Exige dos velas M1 completas posteriores a la entrada, lo que normalmente tarda
entre dos y tres minutos, además de condiciones M5/M15. Varias pérdidas duran
menos: el SL puede ejecutarse antes de que esta salida sea elegible.
Los cierres auditados posteriores al cambio fueron SL del broker, ninguno por
`structure_invalidation_exit`. El error previo de antigüedad M5/M15 sí estuvo
presente en la primera versión y fue corregido antes de esta auditoría.
Retirar el temporizador no demuestra que las salidas nuevas hayan mejorado.
Las reglas de impulso con velas cerradas deben distinguirse de las protecciones
de precio que se revisan en cada ciclo.

### 8. Confirmación de stops y trazabilidad insuficientes

`ExchangeClient.modify_position_stops` registra advertencias de rechazo y retorna
sin indicar fallo. El gestor guarda el SL local aun así; puede interpretar como
protegido algo que MT5 no aceptó. Además, `_execute_order` puede reintentar sin
stops ante 10016 y la reaplicación no tiene confirmación robusta. Son riesgos de
código; no se demostró que explicaran los cierres de esta muestra.
La reconciliación etiqueta SL normales como `exchange_desync_closed` y guarda
el precio local al reconciliar, no siempre el fill de cierre. Ejemplo +$0.54:
BD 79906.92 frente a deal MT5 79920.13; el PnL sí coincide porque se consulta el broker.
También la ruta de cierre local continúa tras una excepción al enviar el cierre;
debe verificarse posición/cantidad efectiva antes de declararla cerrada.

## Prioridades propuestas (no implementadas en esta revisión)

1. Corregir pico absoluto/estancamiento y confirmar SL real aceptado en MT5.
2. Recalcular riesgo con fill, verificar stops y conservar motivos/precios reales
   de cierre. No abrir sin protección confirmada como fallback silencioso.
3. Corregir ventana de ruptura, etiquetado y confirmación compartida para entradas
   modulares y alternativas; evitar que HOLD se convierta en una entrada menos exigente.
4. Hacer coherentes los vecinos/mínimo de RAG y validar ML por dominio. No bajar
   mínimos arbitrariamente ni vender el registro de memoria como autoentrenamiento.
5. Separar invalidación rápida de gestión multitemporal y medirlas en demo, sin
   borrar el periodo perdedor. No ampliar a $6 ni eliminar controles por intuición.

Esta muestra identifica fallos y un resultado negativo, no permite prometer que
corregirlos genere rentabilidad. Cualquier ejecución nueva puede cambiar el saldo.
