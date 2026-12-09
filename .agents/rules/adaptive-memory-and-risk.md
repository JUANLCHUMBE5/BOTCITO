# Reglas de Memoria Adaptativa y Gestión de Riesgo (Trading Bot)

## 1. Coherencia Matemática en Motores de Memoria (RAG / k-NN)
- El parámetro de muestras mínimas requeridas (`min_samples`) **NUNCA** debe ser superior al límite de corte de vecinos más cercanos (`k_neighbors`).
- En sistemas de inferencia en tiempo real para scalping, fijar `k_neighbors = 10` y `min_samples <= 3` para permitir que el sistema aprenda y aplique vetos/bonificaciones desde las primeras observaciones empíricas.
- Si un patrón acumula $\ge 3$ antecedentes con WinRate $\le 35\%$, el motor RAG debe aplicar obligatoriamente una penalización crítica (`confidence_delta <= -12.0`) que resulte en el veto total de la orden.

## 2. Protección Dinámica por Setup (SetupCircuitBreaker)
- Todo setup algorítmico debe estar sujeto a un disyuntor por racha adversa:
  - 3 pérdidas consecutivas en un mismo par -> congelación obligatoria (cooldown de al menos 120 minutos).
  - WinRate crítico ($\le 25\%$) con PnL acumulado negativo en una ventana móvil de 4 a 5 trades -> congelación hasta nueva sesión.
- Queda prohibido permitir que un setup perdedor siga enviando órdenes indefinidamente sin auto-bloqueo.

## 3. Calibración de Stop Loss por Microestructura
- En activos de alta volatilidad intrínseca (como Oro `XAUUSD` o Cripto `BTCUSDT`), la distancia del Stop Loss debe basarse en la estructura del mercado y el ATR (mínimo 1.8x ATR en M1 o 2.80 puntos en Oro).
- Jamás debe comprimirse la distancia del Stop Loss por debajo del ruido normal del spread para forzar un límite monetario; el riesgo monetario debe controlarse reduciendo el volumen de lotes.

## 4. Aislamiento Estricto de Posiciones y Módulos de Salida
- Una posición abierta NUNCA debe ser evaluada por un módulo de invalidación de setups ajeno mediante fallbacks implícitos o variables globales huérfanas (`_active_position_setup_id`). Si no posee ID explícito registrado al abrirla, no pertenece al tracker.
- Todo módulo de invalidación previa DEBE verificar simetría direccional estricta: un setup bajista (SHORT) jamás tiene autoridad para cerrar o invalidar una posición alcista (LONG), y viceversa.

## 5. Cooldown Direccional Obligatorio Post-Pérdida (Anti-Ametralladora)
- Si una posición se cierra por Stop Loss en una dirección (`LONG` o `SHORT`), el sistema DEBE imponer un enfriamiento mínimo de al menos 1 vela completa (60 a 90 segundos) sobre ESA MISMA DIRECCIÓN en ese instrumento para evitar comprar/vender repetidamente contra el mismo impulso adverso.
- La dirección contraria DEBE permanecer operativa para no impedir que el bot capture giros de mercado confirmados.

## 6. Restricción de Apalancamiento para Cuentas Micro (< $30 USD)
- Cuando el balance o equidad de la cuenta sea inferior a $30 USD, el número máximo de posiciones abiertas concurrentes en todo el portafolio DEBE limitarse a exactamente 1 (UNA).
- Queda prohibido el piramidaje en cuentas micro hasta que la cuenta acumule el margen libre suficiente (> $50 USD) para evitar saturar el margen o generar llamadas de margen.

## 7. Protocolo de Maduración de Posiciones (Regla de 2 a 3 Velas M1)
- Toda posición abierta en temporalidad M1 DEBE contar con una ventana de maduración obligatoria de al menos 2 a 3 velas cerradas completas (120 a 180 segundos) antes de que el evaluador pueda activar salidas por agotamiento de momentum (`momentum_exhaustion_exit`) o revisiones estructurales anticipadas.
- Las únicas condiciones autorizadas para cerrar una posición antes de las 3 velas son:
  1. Toque del Stop Loss técnico en el broker.
  2. Toque del Take Profit fijado.
  3. Activación de protección de Breakeven en terreno positivo (garantizando ganancia o empate).

## 8. Filtro Francotirador Estricto para Operativa con 0.02 Lotes en Oro (XAUUSD)
- En cuentas con capital ajustado operando con 0.02 lotes en Oro, queda prohibida la toma de operaciones con score inferior a 80.0 puntos.
- Toda entrada debe satisfacer confluencia triple:
  1. Volumen institucional mayor al promedio reciente (ratio >= 1.25x).
  2. Vela de confirmación cerrada a favor del movimiento (no entrar en cuchillos cayendo ni cohetes alcistas sin vela de giro).
  3. Alineación con la estructura de tendencia M5.
- La protección de Breakeven (Stop Loss a precio de entrada + spread) DEBE armarse automáticamente cuando la ganancia flotante alcance +$1.20 USD para eliminar por completo el riesgo de pérdida sobre el capital.


