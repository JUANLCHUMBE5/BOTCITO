# Documentación maestra — Nexus Quantum Trading Bot

Última actualización: 25 de agosto de 2026.

Este documento describe lo que se analizó, implementó y dejó activo. La fuente efectiva de configuración es `config/settings.json`; si este documento y el archivo JSON difieren, prevalece el JSON.

## 1. Resumen ejecutivo

Nexus Quantum es un bot algorítmico conectado al terminal de Exness mediante MetaTrader 5. Analiza varios instrumentos, genera señales LONG y SHORT, compara candidatos y administra una única cuenta PAPER compartida.

Estado actual:

| Elemento | Valor |
|---|---:|
| Modo | `paper` |
| Cuenta lógica | `cuenta_mt5_paper_10_survival_run1` |
| Capital inicial | USD 10.00 |
| Balance observado al actualizar | USD 9.20 |
| Equity observado al actualizar | USD 9.20 |
| Posiciones abiertas | 0 |
| Operaciones cerradas de la corrida | 2 (1 ganada, 1 perdida) |
| Perfil | Conservador |
| Modo experimental rompe-reglas | Activado, exclusivamente en PAPER |
| Conexión MT5 | Activa y verificada |
| Operaciones reales autorizadas | No |

No existe garantía de rentabilidad. La finalidad de esta etapa es obtener evidencia en PAPER antes de considerar una prueba demo y, sólo después, evaluar dinero real.

## 2. Trabajo realizado

Durante el desarrollo se realizaron estas etapas:

1. Se revisaron registros y capturas de operaciones manuales en BTC para entender el comportamiento deseado: entrar en impulsos cortos, evitar un TP que corte tendencias fuertes y proteger ganancias mediante break-even y trailing.
2. Se construyó el motor LONG/SHORT con indicadores, análisis multi-timeframe, zonas, sesión y microestructura.
3. Se creó un dashboard local con precios, velas, estado, señales, posiciones, PnL, historial y auditoría.
4. Se habilitó una fase experimental de múltiples setups para comparar entradas. Esa fase permitía saltarse filtros únicamente en PAPER.
5. Se reactivó el modo experimental PAPER para comparar múltiples setups sin límite de cantidad de entradas, manteniendo intactos los controles monetarios.
6. Se separó el ledger PAPER por nombre de cuenta para no mezclar depósitos o resultados de corridas anteriores. Los balances cercanos a USD 47 observados anteriormente procedían del estado acumulado previo; no representaban una única operación ganadora desde USD 10.
7. Se limitaron posiciones, entradas diarias, pérdida diaria y objetivo diario.
8. Se configuraron BTC y EURUSD para ejecución; oro quedó sólo para análisis.
9. Se sustituyeron las conexiones MT5 duplicadas por un solo cliente compartido por cuenta.
10. Se añadió un coordinador global: BTC y EURUSD compiten en la misma vela y gana el candidato elegible con mayor score.
11. Se corrigió el dashboard para que precio, bid/ask y vela actual procedan del tick vivo de MT5, mientras las señales siguen utilizando velas cerradas.
12. Se creó y compiló el EA `NexusGuardian` en MetaEditor como respaldo de protección. Compilación: 0 errores y 0 advertencias. Permanece desactivado y no está adjunto a la cuenta real.
13. Se protegieron credenciales y tokens mediante variables de entorno.
14. Tras analizar un breakout real de BTC, se corrigió el lotaje para que `0.02` sea un tope y el volumen disminuya automáticamente cuando el stop no cabe en el presupuesto.
15. Se añadió reserva del riesgo diario restante antes de una entrada; el bot ya no puede abrir una operación cuyo riesgo mínimo sobrepase el margen restante del circuit breaker.
16. Se amplió el análisis 15m/1h con rupturas estructurales y secuencias de máximos/mínimos crecientes o decrecientes.
17. Se trasladó el disparador experimental de 5m a 1m y se añadió M5 al contexto, manteniendo M15 y H1.
18. Se añadió `swing_reversal`: confirma un pivote cerrado y exige romper el extremo opuesto de esa vela antes de entrar, sin esperar extremos de RSI/MACD.
19. Se reestructuró la base de código en una arquitectura modular por capas (`backend/`, `frontend/`, `styles/`, etc.) desacoplando controladores, servicios, gestión de riesgo, señales, ejecución e inteligencia, manteniendo compatibilidad total mediante fachadas en `bot/`.

## 3. Arquitectura actual modular

```text
MetaTrader 5 / Exness
        |
        v
backend/execution/exchange_client.py (ExchangeClient compartido y sincronizado)
        |
        +--> backend/services/trader.py (Worker BTCUSDTm) ----+
        +--> backend/services/trader.py (Worker EURUSDm) -----+--> PortfolioSignalCoordinator (backend/risk/)
        +--> backend/services/trader.py (Worker XAUUSDm) -----+           |
                                                                          v
                                                                Reserva global de riesgo
                                                                          |
                                                                          v
                                                              backend/execution/execution.py (OrderExecutor)
                                                                          |
                                                        +-----------------+-----------------+
                                                        |                                   |
                                                   Ledger PAPER                    MT5 real bloqueado

backend/storage/storage.py (PostgreSQL / SQLite) <--> backend/controllers/web_server.py (API REST) <--> frontend/ (React UI)

NexusGuardian MQL5: capa independiente de SL, desactivada por defecto
```

Responsabilidades por Capas:

- `backend/config/`: Gestión de configuración fuertemente tipada, validación y formateadores de moneda.
- `backend/signals/`: Indicadores técnicos, detección de zonas de liquidez (SMC), análisis multi-TF y confluencia.
- `backend/intelligence/`: Motores heurísticos (`SignalEngine`) y modelos supervisados de Machine Learning (`EntryQualityModel`).
- `backend/risk/`: Estado compartido (`AccountRuntime`), dimensionamiento de posición, trailing stops y coordinación de cartera.
- `backend/execution/`: Adaptador MetaTrader 5 y ejecutor de órdenes atómico.
- `backend/storage/`: Repositorio dual de datos (PostgreSQL/SQLite) para posiciones, auditoría y métricas.
- `backend/services/`: Workers de trading, evaluador de posiciones abiertas, reconciliación y notificaciones.
- `backend/controllers/`: Control del bot (pausa, perfil, riesgo) y servidor HTTP REST.
- `frontend/`: Dashboard React + Vite + TypeScript con estilos centralizados en `frontend/src/styles/` (`theme.css`, `global.css`, `index.css`).
- `bot/`: Fachada de retrocompatibilidad con re-exportación transparente hacia `backend.*`.

## 4. Instrumentos

| Símbolo | Estado | Lote | Comentario |
|---|---|---:|---|
| `BTCUSDTm` | Análisis y ejecución PAPER | Hasta 0.02 | El riesgo puede reducirlo a 0.01 |
| `EURUSDm` | Análisis y ejecución PAPER | 0.02 | Forex principal |
| `XAUUSDm` | Sólo análisis | 0.01 configurado | No puede abrir operaciones |

No están incorporados al bot: USDJPY, CADJPY, GBPUSD ni USTEC. USTEC fue descartado para esta prueba porque el terminal exige un mínimo de 0.05 lotes y su volatilidad no es apropiada para USD 10.

El límite es global: BTC y EURUSD pueden mantener hasta dos posiciones simultáneas entre ambos, siempre que la segunda alcance el score mínimo configurado y exista margen PAPER disponible.

## 5. Motor de análisis

Temporalidades:

- `1m`: señal principal sobre vela cerrada para tomar decisiones.
- `5m`: contexto rápido de tendencia y estructura.
- `15m`: alineación de tendencia intermedia.
- `1h`: tendencia macro.
- El dashboard permite consultar otras temporalidades sin modificar el timeframe de decisión.

Factores evaluados:

- EMA 20, EMA 50 y EMA 200.
- RSI 14.
- MACD, señal e histograma.
- ATR y volatilidad porcentual.
- Volumen relativo y picos de volumen.
- Momentum y distancia respecto a EMA 20.
- VWAP móvil.
- Breakouts y pullbacks.
- Zonas de oferta/demanda y liquidez cercana.
- Contexto de sesión.
- Tendencia de 15 minutos y 1 hora.
- Estructura 5m/15m/1h: rupturas y secuencias de máximos/mínimos.
- Spread, slippage y disponibilidad real del mercado.
- Microestructura mediante bid/ask y libro cuando está disponible.

La estrategia calcula independientemente un score LONG y SHORT. La dirección elegida todavía debe superar los filtros monetarios, operativos y de cartera.

## 6. Ranking global de entradas

En cada vela cerrada:

1. BTC y EURUSD calculan sus candidatos.
2. Cada candidato informa dirección, score y elegibilidad.
3. El coordinador espera una ventana corta para reunir ambos resultados.
4. Gana el candidato elegible con score más alto.
5. Si existe empate, el orden por símbolo hace el resultado determinista.
6. El ganador todavía debe reservar el único cupo de cartera y superar el dimensionamiento.
7. El perdedor queda registrado en auditoría como bloqueado por ranking global.

Esto elimina el problema anterior en el que el primer hilo que terminaba su cálculo podía ocupar el cupo aunque existiera una señal mejor.

## 7. Reglas de entrada activas

- Modo PAPER obligatorio en esta etapa.
- Perfil conservador.
- Score mínimo: 75/100.
- Máximo de posiciones simultáneas: 2; la segunda exige score 60 o superior.
- Máximo de entradas diarias: 2.
- Riesgo presupuestado por entrada: 10% del balance.
- Con USD 10, presupuesto máximo aproximado: USD 1 por entrada.
- El lote configurado es un máximo. El volumen se reduce para respetar el presupuesto; si ni siquiera el lote mínimo cabe, la entrada se rechaza.
- Antes de entrar se descuenta virtualmente el riesgo diario ya consumido. No se permite que una nueva pérdida potencial atraviese el límite diario configurado.
- Spread máximo general: 0.08%.
- Slippage máximo: 0.12%.
- Debe existir cotización bid/ask válida y el instrumento debe estar habilitado en MT5.
- En el laboratorio PAPER, `max_daily_entries = 0` permite entradas ilimitadas por cantidad. Todavía se bloquean entradas al alcanzar el límite monetario diario, objetivo diario, circuit breaker, cooldown o pausa manual.
- La configuración de sólo análisis tiene prioridad sobre cualquier señal de XAUUSD.

No hay una hora obligatoria de entrada. El bot analiza continuamente mientras está ejecutándose. Las 20:00 pueden coincidir con cambios de liquidez, pero no son una orden para entrar.

## 8. Gestión monetaria

| Regla | Valor |
|---|---:|
| Capital PAPER | USD 10.00 |
| Fracción máxima por entrada | 10% |
| Pérdida diaria máxima | Desactivada en el laboratorio PAPER |
| Objetivo diario realizado | Desactivado en el laboratorio PAPER |
| Entradas máximas por día | Sin límite por reloj (`0`) |
| Posiciones simultáneas | 2 globales; una por símbolo |
| Cooldown después de ganancia | 0 minutos |
| Cooldown después de pérdida | 0 minutos |

La meta no es duplicar la cuenta rápidamente. Primero se evalúa supervivencia, drawdown y consistencia. Una pérdida de USD 1 equivale al 10% de la cuenta, por lo que incluso el perfil actual sigue siendo agresivo en términos porcentuales.

## 9. Stop loss, break-even y trailing

No existe TP fijo: `take_profit_pct = 0` y la escalera de TP está vacía. La posición puede continuar mientras el precio avance favorablemente.

### BTCUSDTm

| Parámetro | Valor |
|---|---:|
| SL fijo inicial | 0.11% |
| Activación break-even | 0.11% favorable |
| Activación trailing | 0.18% favorable |
| Distancia trailing | 0.09% |

Con BTC cerca de USD 79,000, el stop de 0.11% representa aproximadamente USD 87 de distancia. En una cuenta cercana a USD 10 el motor reducirá normalmente el volumen de 0.02 a 0.01 para mantener la pérdida potencial debajo de USD 1. El break-even también espera aproximadamente ese movimiento, evitando proteger demasiado pronto dentro del ruido normal.

### Incidente del breakout del 24 de agosto

- Entrada LONG: USD 79,372.25, score 89.
- Salida por SL: USD 79,323.14, nueve segundos después.
- Pérdida: USD 0.9822.
- ATR aproximado: USD 161.
- Stop anterior: USD 48, equivalente a sólo 0.30 ATR.
- Después del barrido, BTC continuó por encima de USD 79,700.

La corrección no consiste en ampliar el stop conservando obligatoriamente 0.02, porque eso elevaría el riesgo a varios dólares. Ahora el stop puede respirar más y el volumen se adapta al presupuesto.

### EURUSDm

| Parámetro | Valor |
|---|---:|
| SL fijo inicial | 0.04% |
| Activación break-even | 0.05% favorable |
| Activación trailing | 0.08% favorable |
| Distancia trailing | 0.035% |

### Funcionamiento simétrico

- LONG: el SL sólo puede subir.
- SHORT: el SL sólo puede bajar.
- Al activarse break-even, el stop incorpora spread, fees configurados y un pequeño buffer.
- Al activarse trailing, el stop continúa detrás del mejor precio.
- Si el mercado retrocede hasta el stop, se cierra y se conserva la parte protegida.
- Si continúa a favor, no se cierra por un TP fijo.
- También puede cerrar por SL inicial, circuit breaker o cierre manual.

## 10. Modos normal y experimental

El motor experimental contiene estos setups:

- `ema_cross`
- `breakout`
- `pullback_rejection`
- `rsi_reversal`
- `macd_momentum`
- `trend_continuation`
- `mean_reversion`
- `candle_impulse`
- `swing_reversal`

Estado actual: `experiment.enabled = true`, `bypass_entry_filters = true` y `bypass_cooldowns = true`.

El bot está en modo rompe-reglas únicamente en PAPER: puede rotar setups y saltarse filtros/cooldowns para recopilar resultados. `bypass_monetary_risk = true`, el límite de entradas, el objetivo diario y el circuit breaker diario están desactivados durante este laboratorio. La configuración impide habilitar el experimento si `trading_mode` no es PAPER.

La frontera dura del experimento es el capital PAPER original de USD 10 más o menos el PnL realmente acumulado. No se añaden depósitos ficticios, el saldo nunca puede ser negativo, una orden se rechaza si su margen no cabe en el saldo libre, cada posición conserva SL y pueden coexistir hasta dos posiciones.

Correcciones basadas en pérdidas observadas: `pullback_rejection` exige ahora impulso y M15 compatibles con la dirección para no intentar atrapar una caída con una sola vela de rechazo. `swing_reversal` puede operar un giro contra el contexto mayor, pero sólo después de confirmar un pivote cerrado y una ruptura de la vela pivote. Las posiciones que sigan sin break-even ni trailing vencen a los 45 minutos en BTCUSDTm y 120 minutos en EURUSDm; una posición ya protegida puede continuar abierta.

No existe una espera horaria obligatoria después del cierre en este laboratorio. El bot puede volver a entrar en la vela siguiente si aparece una señal diferente o renovada y conserva las validaciones de movimiento, margen, SL y cupos de cartera.

Cuando `bypass_entry_filters = true`, los setups experimentales omiten el umbral normal `min_entry_score` y los vetos de spread/slippage; todos esos valores se conservan en la auditoría para poder comparar resultados con costos y condiciones reales.

## 11. Dashboard

Dirección local: `http://127.0.0.1:8080`.

Muestra:

- Balance y equity.
- PnL diario.
- Operaciones ganadas/perdidas y win rate.
- Posiciones abiertas y riesgo monetario.
- Precio vivo, bid, ask, spread y antigüedad del tick.
- Velas multi-timeframe, incluida la vela actual.
- EMA 20 y EMA 50 en el gráfico.
- Evaluación IA, dirección, score y razones.
- Zonas, tendencia y liquidez.
- Historial de operaciones.
- Auditoría de señales aprobadas y bloqueadas.
- Ranking histórico de setups experimentales.
- Controles de pausa, reanudación, perfil y cierre forzado.

Las señales usan velas cerradas para evitar decisiones sobre una vela todavía cambiante. La interfaz usa el tick vivo para que precio, PnL y vela actual se muevan en tiempo real.

## 12. Persistencia y recuperación

Base principal:

- Motor: PostgreSQL.
- Host: `127.0.0.1`.
- Puerto: `5433`.
- Base: `trading_bot`.
- Usuario: `postgres`.
- Contraseña: variable `POSTGRES_PASSWORD`.

El almacenamiento conserva:

- precios;
- trades y PnL;
- posiciones abiertas;
- snapshots de cuenta;
- auditoría de decisiones;
- circuit breaker;
- ledger PAPER;
- resultados por setup experimental.

La cuenta lógica `cuenta_mt5_paper_10_survival_run1` separa esta prueba de las corridas anteriores. Reiniciar el proceso no debe borrar una posición PAPER activa: el estado se reconstruye desde la base.

En modo real existe reconciliación para detectar posiciones MT5 no registradas localmente o cierres realizados fuera del bot.

## 13. MetaTrader 5 y Exness

- Broker configurado: Exness.
- Servidor: `Exness-MT5Real11`.
- Cuenta MT5 esperada: `196796763`.
- Apalancamiento de cuenta mostrado: 1:2000; cada instrumento puede imponer condiciones distintas.
- El bot verifica login y servidor antes de considerarse listo.
- Aunque el terminal está conectado a una cuenta real, `trading_mode=paper` evita que `OrderExecutor` envíe entradas reales.
- Las órdenes futuras del bot llevarían `magic_number=26082401` y comentario con prefijo `NEXUS`.

## 14. NexusGuardian MQL5

Archivos:

- Fuente versionada: `mql5/NexusGuardian.mq5`.
- Copia MetaEditor: `MQL5/Experts/NexusGuardian.mq5`.
- Binario compilado: `MQL5/Experts/NexusGuardian.ex5`.

Propósito:

- No genera señales.
- No abre posiciones.
- Sólo reconoce posiciones con magic `26082401` o comentario `NEXUS`.
- Puede colocar SL de emergencia cuando falta.
- Aplica break-even y trailing para LONG y SHORT.
- Respeta la distancia mínima permitida por el símbolo.
- Conserva el TP existente.
- Puede limitarse al símbolo del gráfico.

Seguridad actual:

- `EnableGuardian=false` por defecto.
- No está adjunto automáticamente a ningún gráfico.
- No se activará en la cuenta real durante la etapa PAPER.
- Antes de utilizarlo deberá probarse en demo, una instancia por instrumento y con parámetros específicos.

## 15. MCP de MetaTrader

Servidores locales:

- MetaEditor MCP: `http://127.0.0.1:22345/mcp`.
- Terminal MCP: `http://127.0.0.1:22346/mcp`.

El token se carga desde `MT5_MCP_TOKEN`. Los archivos `.mcp.json` y `.codex/config.toml` contienen referencias a la variable, no el token en texto plano.

MCP se usa para:

- consultar cuenta, símbolos, posiciones y cotizaciones;
- leer/escribir archivos autorizados de MQL5;
- compilar y verificar Expert Advisors;
- ejecutar diagnósticos y backtests cuando corresponda.

No se usa como canal autónomo de órdenes de producción.

## 16. Seguridad de credenciales

Variables esperadas en `.env`:

- `EXNESS_MT5_PASSWORD`
- `POSTGRES_PASSWORD`
- `TELEGRAM_BOT_TOKEN`
- `TELEGRAM_CHAT_ID`
- `NEWS_API_KEY`
- `WEB_DASHBOARD_TOKEN`
- `MT5_MCP_TOKEN`

Controles implementados:

- `.env` está ignorado por Git.
- Contraseñas no se almacenan en `settings.json`.
- MCP usa `bearer_token_env_var` o interpolación desde entorno.
- Dashboard restringido a localhost.
- Modo real exige contraseña y verificación de cuenta.
- Experimentos prohibidos fuera de PAPER.
- Oro bloqueado para ejecución mediante override explícito.

Acción pendiente de seguridad: el token MCP fue expuesto en una conversación/captura. Aunque ya no está escrito en el proyecto, debe regenerarse en MetaTrader y reemplazarse en `.env`; moverlo no invalida el token anterior.

## 17. Telegram

Telegram está habilitado y admite:

- `/status`
- `/pnl`
- `/stop`
- `/resume`
- `/close`
- `/settings`
- cambio de perfil;
- cambio de fracción de riesgo;
- cambio del peso histórico.

Las notificaciones incluyen inicio, entradas, salidas, errores y circuit breaker según configuración.

## 18. Pruebas y validaciones

La suite actual contiene 30 pruebas automáticas aprobadas.

Cobertura principal:

- configuración segura;
- restricciones de modo real;
- dimensionamiento por riesgo;
- volumen fijo y overrides por símbolo;
- pérdida potencial;
- break-even;
- circuit breaker;
- límite compartido de posiciones;
- ranking global concurrente;
- ledger PAPER y almacenamiento;
- setups experimentales;
- seguridad de cuenta MT5.

Comando:

```powershell
python -m pytest -q
```

Resultado verificado al documentar:

```text
30 passed
```

## 19. Puesta en marcha

```powershell
python diagnose.py
python -m pytest -q
python main.py
```

Dashboard:

```text
http://127.0.0.1:8080
```

Antes de iniciar se deben confirmar:

1. MetaTrader abierto y conectado a la cuenta/servidor configurados.
2. Algo Trading disponible, aunque PAPER no envía órdenes.
3. PostgreSQL disponible en el puerto 5433.
4. `.env` completo.
5. `trading_mode` permanece en `paper`.
6. No existe otra instancia de `main.py` usando la misma base y puerto.

## 20. Criterios antes de dinero real

No se debe cambiar a real sólo porque una o dos operaciones resulten positivas.

Mínimos recomendados para evaluar la siguiente fase:

1. Ejecutar PAPER durante varias sesiones y condiciones de mercado.
2. Acumular al menos 50–100 operaciones comparables.
3. Medir win rate, PnL neto, profit factor, expectativa y drawdown máximo.
4. Confirmar que los beneficios medios superan spread, slippage y posibles comisiones.
5. Verificar cierres LONG y SHORT, reinicios y reconciliación.
6. Probar `NexusGuardian` en una cuenta demo, nunca primero en real.
7. Reducir el riesgo porcentual: con USD 10, perder USD 1 es perder 10%.
8. Revisar manualmente cada trade de prueba contra MT5.
9. Definir un interruptor de emergencia y un procedimiento de recuperación.
10. Autorizar explícitamente el cambio de `paper` a `real`.

## 21. Decisiones actuales y asuntos pendientes

- Continuar sólo con BTCUSDTm y EURUSDm para ejecución.
- Mantener XAUUSDm únicamente como observación.
- No añadir USDJPY, CADJPY, GBPUSD ni USTEC hasta obtener una muestra útil.
- Mantener 0.02 como tope solicitado, permitiendo reducción automática a 0.01 cuando el riesgo lo exija.
- Permitir hasta dos posiciones globales; la segunda sólo puede abrirse cuando
  la primera ya protege beneficio mediante break-even o trailing.
- Mantener score mínimo 75.
- No habilitar todavía `NexusGuardian`.
- Regenerar el token MCP expuesto.
- El break-even de BTC permanece porcentual y fue ampliado a 0.11% para evitar cierres dentro del ruido; el modelo fijo de USD 20 no es adecuado para la volatilidad observada.
- La interfaz y los workers siguen dentro del mismo proceso Python; el acceso MT5 sí está centralizado y sincronizado. Una separación completa del dashboard en otro proceso sería una mejora futura, no una característica ya implementada.

## 22. Archivos principales

| Archivo | Responsabilidad |
|---|---|
| `main.py` | Inicio, dependencias compartidas, workers y dashboard |
| `config/settings.json` | Configuración efectiva |
| `bot/config.py` | Carga y validación segura |
| `bot/exchange_client.py` | Gateway sincronizado MetaTrader 5 |
| `bot/trader.py` | Ciclo por símbolo |
| `bot/signal_coordinator.py` | Ranking global de señales |
| `bot/strategy.py` | Scoring LONG/SHORT y parámetros de posición |
| `bot/position_evaluator.py` | Break-even, trailing y cierres |
| `bot/execution.py` | Apertura/cierre y validación monetaria |
| `bot/risk.py` | Estado compartido y circuit breaker |
| `bot/reconciliation.py` | Sincronización de posiciones reales |
| `bot/storage.py` | Persistencia PostgreSQL/SQLite |
| `bot/web_server.py` | API y dashboard local |
| `bot/experiment.py` | Setups de prueba PAPER |
| `bot/ml_filter.py` | Features compartidas y filtro de calidad ML |
| `bot/zones.py` | Sesión, oferta/demanda y liquidez |
| `scripts/download_mt5_training_data.py` | Descarga de velas recientes del broker |
| `scripts/extend_training_history.py` | Ampliación y trazabilidad del histórico |
| `scripts/train_entry_quality_model.py` | Dataset, entrenamiento y validación temporal |
| `mql5/NexusGuardian.mq5` | EA de protección sin entradas |
| `diagnose.py` | Diagnóstico previo al arranque |
| `watchdog.py` | Supervisión/reinicio del proceso |
| `tests/` | Suite automatizada |

## 23. Interpretación correcta de resultados

- Balance no es lo mismo que equity cuando existe una posición abierta.
- PnL flotante todavía no es ganancia realizada.
- Un win rate alto no garantiza rentabilidad si la pérdida media supera la ganancia media.
- Dos ganancias y una pérdida no constituyen una muestra suficiente.
- Un aumento de balance sólo es atribuible al bot si el ledger de esa corrida demuestra entradas, salidas y PnL correspondientes.
- Las “rachas de fuego” o probabilidades de zona son factores de confluencia, no certezas sobre la dirección futura.
- Ausencia de entradas puede significar que el mercado no supera score, volatilidad, spread, recorrido o ranking; no necesariamente que el bot esté detenido.

Esta documentación debe actualizarse junto con cualquier cambio de reglas, símbolos, lotaje, modo o arquitectura.

## 24. Dataset y filtro de calidad entrenado (25-08-2026)

Se construyó un pipeline separado del runtime para no entrenar dentro del bucle
que abre operaciones. El conjunto ampliado contiene 1,479,582 velas M1:

- BTCUSDTm: 866,320 velas entre enero de 2025 y agosto de 2026. Para ampliar
  la muestra se usaron klines públicos BTCUSDT y, en el periodo coincidente,
  se dio prioridad a las velas del broker Exness.
- EURUSDm: 613,262 velas entre enero de 2025 y agosto de 2026, construidas a
  partir de ticks históricos de Exness y velas recientes del mismo terminal.

Cada candidato LONG/SHORT se etiqueta comprobando si alcanza primero la
activación del trailing o el stop inicial. Las features incluyen momentum,
RSI, MACD, ATR, volumen, velas, estructura y tendencia M5/M15/H1. El contexto
de temporalidades mayores se desplaza hasta el cierre de cada vela para evitar
usar datos futuros. La división cronológica purgada es 70% entrenamiento, 15%
validación y 15% prueba final.

Resultado actual sobre 545,110 candidatos:

| Métrica | Validación | Prueba final |
|---|---:|---:|
| AUC | 0.5498 | 0.5600 |
| Cobertura al umbral 0.56 | 7.75% | 3.96% |
| Expectativa bruta seleccionada | +0.0584 R | -0.0006 R |
| Expectativa bruta sin filtro | -0.0691 R | -0.0909 R |

Aunque el ranking mejora el conjunto promedio, la expectativa de la prueba
final no supera de forma segura cero. Por ello el artefacto queda instalado en
**modo auditoría** (`approved_for_filter: false`): registra su existencia, pero
no bloquea ni autoriza entradas. Activarlo como filtro con estos resultados
sería sobreajuste. El siguiente entrenamiento sólo podrá activarse si mejora
en datos posteriores que el modelo no haya visto. Ningún dataset o modelo puede
garantizar ganancias ni eliminar las pérdidas.

## 25. Corrección posterior a las 52 operaciones PAPER

La reconstrucción del ledger encontró un pico estimado de USD 24.39. Las 37
operaciones posteriores produjeron 15 ganancias, 22 pérdidas y devolvieron
USD 8.79. El trailing era rentable; el deterioro se concentró en entradas que
alcanzaron directamente el stop, especialmente `swing_reversal`.

Se aplicaron estas correcciones sin cambiar el lote solicitado de 0.02:

- Las entradas se calculan con velas M1 cerradas; la vela en formación sólo se
  usa para visualización y gestión de posiciones.
- Una vela M5 cerrada confirma el setup antes de ejecutar en M1. M15/H1 siguen
  actuando como régimen. Un impulso M1 excepcional requiere alineación mayor.
- `swing_reversal` ya no puede ignorar una oposición clara de M15/H1 y exige
  confirmación M5.
- La confluencia mínima subió de uno a dos grupos independientes.
- Una segunda posición sólo se permite cuando la primera ya está protegida.
- Al alcanzar USD 1 de ganancia, se instala un piso aproximado de USD 0.75. Si
  la ganancia permanece entre USD 1 y USD 1.70 sin mejorar al menos USD 0.15
  durante tres minutos, se cierra. Si supera esa banda, se deja correr y actúa
  el trailing habitual.
- Cuando la ganancia realizada diaria alcanza USD 5, se conserva como piso el
  70% del mejor PnL realizado del día. Si se devuelve esa fracción, no se
  autorizan entradas nuevas durante la jornada.

Estas protecciones reducen la repetición del fallo observado, pero no garantizan
que una entrada individual gane ni sustituyen una validación PAPER prolongada.

## 26. Nueva corrida PAPER de USD 10 (`run2`)

El 25-08-2026 se cerró la evaluación anterior sin borrar sus datos. La cuenta
lógica `cuenta_mt5_paper_10_survival_run1` conserva 63 operaciones cerradas y
un saldo final de USD 2.70. No tenía posiciones abiertas al hacer el corte.

La evaluación corregida usa la cuenta lógica
`cuenta_mt5_paper_10_mtf_run2` y comenzó con:

- Balance y equity: USD 10.00.
- PnL: USD 0.00.
- Operaciones cerradas y posiciones abiertas: 0.
- Modo: PAPER; lote máximo solicitado: 0.02.
- Ejecución inicial de la corrida: BTCUSDTm y EURUSDm; XAUUSDm comenzó sólo en
  observación.

Separar las cuentas lógicas evita mezclar las estadísticas del bot corregido con
las pérdidas de la corrida anterior. No se eliminaron operaciones negativas ni
se alteró su PnL: siguen disponibles para auditoría. El objetivo de `run2` es
medir desde cero si los filtros nuevos mejoran expectativa, drawdown y profit
factor. No existe una regla honesta capaz de aceptar solamente operaciones que
terminarán ganando; esa condición sólo se conoce después del cierre.

## 27. Modo scalp PAPER para oro

El 26-08-2026 se habilitó `XAUUSDm` exclusivamente dentro de la corrida PAPER,
con lote 0.01 y parámetros propios que no modifican BTCUSDTm ni EURUSDm:

- Stop inicial de 0.016% (aproximadamente USD 0.70–0.80 al precio observado).
- Break-even desde un movimiento aproximado de USD 0.60.
- Al alcanzar USD 1 de PnL favorable se instala un piso de USD 0.75.
- Si el máximo permanece entre USD 1 y USD 2 sin mejorar USD 0.20 durante un
  minuto, la posición se cierra con `profit_stagnation_exit`.
- Cuando supera USD 2, la salida por estancamiento deja de aplicar y un trailing
  de 0.012% acompaña el movimiento para permitir ganancias mayores.
- Una posición sin protección expira después de 15 minutos.

Estas cantidades son aproximadas porque el spread y el precio de ejecución
pueden cambiar. Esta habilitación no autoriza el modo real.

## 28. Corrección de oportunidades XAU omitidas

La revisión de las marcas visuales y de la auditoría encontró cuatro causas
distintas; no todas eran fallos de detección:

- Los giros más antiguos de M5/M15 ocurrieron antes de habilitar la ejecución
  de XAUUSDm. El gráfico conserva muchas horas de velas, aunque el instrumento
  sólo empezó a ejecutar desde su activación.
- A las 12:57 se detectó un LONG XAUUSDm con score 72, pero la primera posición
  (EURUSDm) aún no estaba protegida. La regla global impidió una segunda entrada.
- Otros rechazos sí encontraron dirección y setup, pero el panel los mostraba
  incorrectamente como `LONG: dirección no seleccionada`.
- Algunas continuaciones alineadas en M15/H1 esperaban una confirmación M5 tan
  tardía que el tramo útil podía haber terminado.

Correcciones aplicadas exclusivamente en PAPER:

- La auditoría conserva ahora la dirección elegida y el veto real; además evita
  guardar la misma decisión repetida cada dos segundos dentro de una vela.
- XAUUSDm puede ocupar el segundo cupo sin exigir que la primera posición esté
  protegida, pero sólo con score mínimo 70 y si el cálculo previo confirma que
  el lote 0.01, margen y comisión caben realmente en el saldo libre.
- Las señales XAU reciben una pequeña prioridad de ranking (+4), sin modificar
  el score técnico mostrado ni desplazar una señal materialmente superior.
- Una vela M1 cerrada puede adelantar la confirmación M5 sólo para XAU cuando su
  cuerpo es al menos 0.40 ATR, volumen al menos 0.90x, momentum y MACD coinciden,
  y M15 y H1 están ambos alineados. `swing_reversal` conserva la obligación de
  confirmar el giro en una vela M5 cerrada.
- El panel expone el motivo de rechazo, el margen previsto y el score usado por
  el ranking global. Una señal sin capital suficiente deja de aparecer como
  ejecutable.

Estas reglas permiten reaccionar antes a un impulso confirmado, pero no pueden
convertir en entrada válida un mínimo o máximo que sólo se reconoce a posteriori.

## 29. Cierre de `run2` e inicio de `run3`

El 26-08-2026 la corrida lógica `cuenta_mt5_paper_10_mtf_run2` terminó sin
posiciones abiertas con balance de USD 1.88 y PnL acumulado de -USD 8.12 sobre
los USD 10 iniciales. Sus operaciones y pérdidas permanecen en la base de datos.

Para continuar el laboratorio PAPER sin alterar ese resultado se creó
`cuenta_mt5_paper_10_mtf_run3`, nuevamente con balance inicial de USD 10,
PnL cero y cero operaciones. Esto es una corrida estadística independiente; no
convierte la corrida anterior en ganadora ni garantiza repetir una racha previa.

## 30. Entradas M1 en rangos (`range_scalp_m1`)

Se añadió una familia de entrada específica para los rebotes cortos observados
en EURUSDm y XAUUSDm. No desactiva la confirmación M5 de los demás setups.

`range_scalp_m1` utiliza sólo información disponible al cierre de la vela:

- Calcula soporte y resistencia con las 12 velas M1 cerradas anteriores.
- Exige un rango de tamaño útil entre 2 y 12 ATR.
- Requiere al menos dos contactos previos cerca del soporte y dos cerca de la
  resistencia para no confundir una caída tendencial con un rango.
- LONG: vela M1 alcista cerrada, rechazo del soporte, cierre en el 35% superior
  de su rango, avance respecto a la vela anterior y volumen mínimo 0.80x.
- SHORT: condiciones simétricas después de rechazar la resistencia.
- El cuerpo debe medir al menos 0.25 ATR y el nivel no puede calcularse usando
  la propia vela de señal.

Sólo este setup puede ejecutar sin confirmación M5. Rupturas, continuaciones,
pullbacks y `swing_reversal` conservan sus reglas anteriores.
