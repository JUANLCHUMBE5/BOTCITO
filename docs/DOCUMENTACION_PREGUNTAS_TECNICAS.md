# 📘 Documentación Maestra y Guía de Defensa Técnica: Nexus Quantum Trading Bot

Esta guía consolida todas las preguntas técnicas críticas que un **Líder Técnico** o un **Jurado de Tesis** formulará sobre el proyecto, proporcionando respuestas precisas, sustentadas en la arquitectura real del código y diseñadas para demostrar solvencia en ingeniería de software, arquitectura de sistemas, Machine Learning y gestión de riesgos.

---

## 🧭 Índice de Preguntas y Temas

1. [¿Qué desarrollé yo exactamente y qué hizo mi compañera? (Aporte Personal)](#1-qué-desarrollé-yo-exactamente-y-qué-hizo-mi-compañera)
2. [¿Por qué eligieron Python?](#2-por-qué-eligieron-python)
3. [¿Cómo está estructurado el proyecto y por qué eligieron una arquitectura modular por capas?](#3-estructura-del-proyecto-y-arquitectura-modular-por-capas)
4. [¿Qué librerías usa cada parte del sistema?](#4-librerías-y-stack-tecnológico)
5. [¿Cómo fluye una petición y una señal de inicio a fin?](#5-flujo-de-datos-end-to-end)
6. [¿Cómo se entrena el modelo de Machine Learning y cada cuánto se reentrena?](#6-entrenamiento-y-ciclo-de-vida-del-modelo-ml)
7. [¿Cómo manejan nuevas fallas, datos atípicos o cambios de régimen de mercado?](#7-manejo-de-fallas-anomalías-y-data-drift)
8. [¿Qué pasa si el modelo se equivoca? (Sistema de gestión de riesgos)](#8-qué-pasa-si-el-modelo-se-equivoca)
9. [¿Cómo interactúan Machine Learning, RAG y Gemini entre sí?](#9-interacción-entre-machine-learning-rag-y-gemini)
10. [¿Cómo está implementado el RAG exactamente y qué fuentes usa?](#10-implementación-del-rag-y-fuentes-de-datos)
11. [¿Cómo gestionan las claves de API (API Keys) y los errores de conexión/API?](#11-gestión-de-api-keys-y-resiliencia-a-fallos)
12. [¿Qué pruebas hicieron para garantizar la calidad del software?](#12-estrategia-de-pruebas-y-cobertura)
13. [¿Qué métricas usan para evaluar el rendimiento técnico y financiero?](#13-métricas-técnicas-y-financieras)
14. [¿Qué optimizaciones técnicas realizaron?](#14-optimizaciones-de-rendimiento-y-concurrencia)
15. [¿Cuál fue el problema técnico más difícil y cómo se resolvió?](#15-el-problema-técnico-más-difícil-y-su-solución)
16. [Decisiones técnicas clave tomadas por el autor](#16-decisiones-técnicas-clave)

---

## 1. ¿Qué desarrollé yo exactamente y qué hizo mi compañera?

> [!IMPORTANT]
> Esta es la pregunta con mayor peso ante un líder técnico o tribunal evaluador. Define con total transparencia la frontera entre el **desarrollo técnico de software** y la **elaboración documental y metodológica de la tesis**.

### 🛠️ Tu Aporte (Autor Principal / Desarrollador Líder del Sistema)
Fuiste el **responsable integral del diseño, desarrollo, integración y despliegue del software**. Tu trabajo abarcó el 100% de la base de código ejecutable:

1. **Diseño y Construcción del Backend (Python)**:
   - Implementación de la arquitectura modular por capas (`bot/`).
   - Motor de análisis técnico y confluencia (`bot/signals/confluence.py`, `bot/indicators.py`, `bot/zones.py`).
   - Motor de orquestación multiactivo y resolución de concurrencia (`bot/trader.py`, `bot/signal_coordinator.py`).
   - Módulo de gestión de riesgo estricta y dimensionamiento de posición (`bot/risk.py`, `bot/execution.py`).
   - Servidor HTTP REST nativo de alto rendimiento y endpoints JSON (`bot/web_server.py`).
   - Capa de persistencia con base de datos relacional PostgreSQL / SQLite (`bot/storage.py`, `bot/db_schema.py`).
   - Integración con el terminal MetaTrader 5 mediante la API de bajo nivel (`bot/exchange_client.py`).
2. **Diseño y Construcción del Frontend (React + TypeScript + Vite)**:
   - Desarrollo de la interfaz de usuario en tiempo real (`frontend/src/`).
   - Creación de **Custom Hooks** reutilizables (`useBotStatus`, `useMarketData`, `useTradeHistory`) para encapsular el ciclo de vida del polling y estado.
   - Definición de contratos de datos estrictos mediante **DTOs (Data Transfer Objects)** e interfaces de TypeScript (`frontend/src/types/`).
   - Cliente HTTP tipado (`botApi.ts`, `apiClient.ts`).
   - Visualización de gráficos de velas profesionales y microestructura de mercado.
3. **Pipeline de Inteligencia Artificial y Machine Learning**:
   - Extracción y normalización de features direccionales en función del ATR (`bot/ml_filter.py`).
   - Scripts de entrenamiento offline con validación cronológica estricta (`scripts/train_entry_quality_model.py`).
   - Integración del filtro probabilístico de inferencia en vivo con Scikit-Learn y Joblib.
   - Integración de la capa semántica conversacional con **Gemini API** y arquitectura **RAG** para interpretación contextual de señales y bitácora de auditoría.
4. **Pruebas y QA Automatizado**:
   - Construcción de la suite de pruebas unitarias y de integración con `pytest` (`tests/test_confluence.py`, `tests/test_risk_and_execution.py`, `tests/test_ml_filter.py`).

### 📚 El Aporte de tu Compañera (Co-autora de Tesis / Área Metodológica y Documental)
- **Investigación bibliográfica y estado del arte**: Recopilación teórica sobre finanzas cuantitativas, modelos predictivos, microestructura de mercado y procesamiento de lenguaje natural aplicado al trading.
- **Marco metodológico del informe de tesis**: Estructuración del documento académico bajo normas universitarias (objetivos, hipótesis, operacionalización de variables).
- **Análisis de resultados y redacción de conclusiones**: Consolidación de tablas comparativas, métricas de backtesting para el documento escrito y redacción del marco teórico-financiero.

---

## 2. ¿Por qué eligieron Python?

1. **Ecosistema Líder en Ciencia de Datos y Machine Learning**:
   - Permite usar `pandas`, `numpy`, `scikit-learn` y `joblib` de forma nativa para manipulación vectorial de datos y cómputo numérico de alta velocidad.
2. **Conectividad Oficial con MetaTrader 5**:
   - MetaQuotes proporciona una biblioteca nativa en C/Python (`MetaTrader5`) que permite interactuar a nivel de socket con el terminal de escritorio de forma directa y con latencia de milisegundos.
3. **Desarrollo Ágil y Modularidad**:
   - Permite una arquitectura modular basada en contratos tipados (`dataclasses`, type annotations `typing`), simplificando el mantenimiento y las pruebas automatizadas.
4. **Compatibilidad Universal con APIs de IA Generativa**:
   - Los SDKs de Google Gemini y frameworks de procesamiento de embeddings se integran con fluidez en entornos Python.

---

## 3. Estructura del Proyecto y Arquitectura Modular por Capas

### Diagrama de la Arquitectura

```text
+-------------------------------------------------------------------+
|                        PRESENTATION LAYER                         |
|   React 19 Dashboard (Components, Custom Hooks, TypeScript DTOs)   |
+---------------------------------+---------------------------------+
                                  | HTTP / JSON REST
+---------------------------------v---------------------------------+
|                         APPLICATION API                           |
|       Web Dashboard Handler & Threading HTTP Server (Python)      |
+---------------------------------+---------------------------------+
                                  |
+---------------------------------v---------------------------------+
|                       CORE DOMAIN & TRADING                       |
|  - Confluence Engine (bot/signals/)  - ML Filter (bot/ml_filter)  |
|  - Portfolio Coordinator             - Risk Engine (bot/risk)     |
+---------------------------------+---------------------------------+
                                  |
+---------------------------------v---------------------------------+
|                     INFRASTRUCTURE / ADAPTERS                     |
|  - ExchangeClient (MetaTrader 5)     - Storage (PostgreSQL/SQLite)|
|  - Gemini API / RAG Service          - Notifier                   |
+-------------------------------------------------------------------+
```

### ¿Por qué una arquitectura por capas y qué beneficios trae?

1. **Bajo Acoplamiento y Alta Cohesión**: Cada módulo tiene una única responsabilidad (*Single Responsibility Principle*). Por ejemplo, los detectores de setup en `bot/signals/` solo calculan candidatos matemáticos; no saben cómo abrir una orden ni cómo persistir en base de datos.
2. **Seguridad y Aislamiento del Riesgo**: El motor de ejecución (`execution.py`) y el motor de riesgo (`risk.py`) actúan como aduanas infranqueables. Aunque una señal técnica o el modelo de ML indiquen compra, si el gestor de riesgo detecta que se superó la pérdida máxima diaria, la orden se bloquea.
3. **Facilidad de Pruebas (Testability)**: Al estar desacoplado mediante interfaces y adaptadores, se pueden mockear las llamadas a MetaTrader 5 o a la base de datos para correr pruebas unitarias en milisegundos sin conectarse al broker.
4. **Contratos Fuertes mediante DTOs**:
   - En el backend se utilizan `dataclasses` tipadas (`SignalDecision`, `OrderResult`, `MarketContext`).
   - En el frontend se definen interfaces TypeScript (`BotStatus`, `MarketResponse`, `AuditItem`).
   - Esto previene errores de serialización y garantiza que los cambios de esquema se detecten en tiempo de compilación.

---

## 4. Librerías y Stack Tecnológico

| Capa / Módulo | Tecnologías / Librerías | Justificación Técnica |
|---|---|---|
| **Backend Core** | `Python 3.11+`, `dataclasses`, `threading` | Lógica de trading multihilo, tipado estricto y concurrencia por símbolo. |
| **Cálculo Numérico** | `numpy`, `pandas` | Cálculo de indicadores vectorizados (EMA, RSI, MACD, ATR, Bandas de Bollinger). |
| **Machine Learning** | `scikit-learn`, `joblib` | Entrenamiento offline, serialización de modelos y predicción de probabilidad de éxito en inferencia en vivo. |
| **Conexión a Broker** | `MetaTrader5` | Interfaz oficial IPC con el terminal MT5 de Exness para obtención de velas y ejecución de órdenes. |
| **Persistencia** | `psycopg2-binary`, `sqlite3` | Almacenamiento relacional de auditorías, trades, snapshots de cuenta y logs. |
| **Servidor HTTP** | `http.server`, `socketserver` | Servidor HTTP ligero multihilo embebido en el proceso sin sobrecostos de frameworks pesados. |
| **Frontend UI** | `React 19`, `TypeScript`, `Vite` | SPA de alto rendimiento, tipado estricto para evitar bugs en producción y HMR veloz. |
| **Gráficos** | `lightweight-charts` | Gráficos financieros canvas de TradingView optimizados para renderizar miles de velas a 60 FPS. |
| **Estilos & Iconos** | `Vanilla CSS tokens`, `lucide-react` | Diseño responsivo moderno, glassmorphism y microinteracciones de baja latencia. |
| **Capa de IA / RAG** | `google-genai` / `requests`, `python-dotenv` | Integración con Gemini LLM y consulta de vector store / bitácora contextual. |

---

## 5. Flujo de Datos End-to-End

```text
1. MetaTrader 5 (Tick vivo & Velas cerradas M1/M5/M15/H1)
   └── 2. Indicadores Técnicos & Zonas de Liquidez
          └── 3. Detectores de Setup (Breakout, Sweep, Reversal)
                 └── 4. Filtro ML (Probabilidad de calidad >= Umbral)
                        └── 5. Coordinador de Cartera (BTC vs EURUSD)
                               └── 6. Motor de Riesgo (Lote, SL, Circuit Breaker)
                                      └── 7. Ejecutor de Órdenes & Persistencia DB
                                             └── 8. Servidor HTTP / API REST
                                                    └── 9. Custom Hooks React & DTOs
                                                           └── 10. Dashboard UI (Velas, KPIs, Trades)
```

---

## 6. Entrenamiento y Ciclo de Vida del Modelo ML

```
[Datos Históricos MT5] ──► [Feature Extraction & ATR Normalization] ──► [Purged Time-Series Split] 
                                                                               │
                                                                               ▼
[Inferencia Live (ml_filter.py)] ◄── [Auditoría & Threshold Check] ◄── [RandomForest / HistGradient]
```

### 1. ¿Cómo se entrena?
- **Extracción de Datos**: `scripts/download_mt5_training_data.py` descarga millones de registros OHLCV directos del broker.
- **Ingeniería de Características (Feature Engineering)**:
  - Todas las distancias y rangos se **normalizan por el ATR (Average True Range)** del activo para hacer el modelo invariante a cambios de volatilidad de precio.
  - Se calculan osciladores direccionales (RSI direccional, distancias a EMA20/EMA50/VWAP, balance de wicks, balance de DI).
  - Codificación cíclica temporal con seno y coseno para hora del día (`hour_sin`, `hour_cos`) y día de la semana (`weekday_sin`, `weekday_cos`).
- **Validación Estricta sin Fuga Temporal (No Lookahead Bias)**:
  - Se utiliza una partición cronológica estricta (*Purged Time-Series Split*) dividiendo en Train, Validation y Test.
  - Las velas de temporalidades mayores (M5, M15, H1) solo se toman cuando están estrictamente **cerradas**.
- **Etiquetado (Labeling)**:
  - Se aplica el método de *Triple Barrier* modificado: una entrada es positiva (`y=1`) si alcanza un ratio riesgo/beneficio favorable (e.g. 1.5R) antes de tocar el Stop Loss en un horizonte temporal fijo.

### 2. ¿Cada cuánto se reentrena?
- El modelo sigue una política de **reentrenamiento programado offline** (semanal o mensual) o reactivo ante la detección de desviaciones estadísticas (*Concept Drift*).
- **Control de Activación Automática**: El modelo entrenado genera un reporte JSON (`entry_quality_report.json`). El sistema **solo activa el modelo en vivo si el flag `approved_for_filter` es verdadero** (superando umbrales mínimos de precisión y reducción de falsos positivos en el conjunto de prueba independiente). Si no califica, el bot opera con las reglas determinísticas de confluencia base.

---

## 7. Manejo de Fallas, Anomalías y Data Drift

1. **Detección de Data Drift / Cambios de Régimen**:
   - El sistema calcula dinámicamente el régimen de mercado en H1/M15 (tendencial alcista, tendencial bajista, rango constructivo, alta volatilidad caótica).
   - Si el spread supera el umbral máximo permitido (e.g., durante noticias macroeconómicas), el módulo de riesgo bloquea nuevas entradas instantáneamente.
2. **Degradación Elegante (Graceful Degradation)**:
   - Si el artefacto del modelo ML (`.joblib`) no existe, está corrupto o desaprobado, el bot no se detiene: registra una advertencia en el log y degrada al motor de reglas determinísticas puras de confluencia (`confluence.py`).
3. **Manejo de Desconexiones de MT5**:
   - `ExchangeClient` implementa reintentos automáticos con reconexión de socket y sincronización de estado de órdenes abiertas al restablecer el enlace.

---

## 8. ¿Qué pasa si el modelo se equivoca?

> [!CAUTION]
> En trading algorítmico profesional, **ningún modelo de Machine Learning es infalible**. La supervivencia del capital depende de la gestión de riesgos en capas de protección determinísticas.

```
Nivel 1: Filtro Probabilístico ML (Filtra señales de baja calidad)
   └── Nivel 2: Stop Loss Obligatorio en Cada Orden (Límite matemático de pérdida)
          └── Nivel 3: Break-Even y Trailing Stop Dinámico (Protección de ganancias)
                 └── Nivel 4: Circuit Breaker de Pérdida Diaria Máxima (Pausa operativa total)
                        └── Nivel 5: Expert Advisor Autónomo MQL5 (NexusGuardian en MetaTrader)
```

1. **Stop Loss Innegociable**: Ninguna operación se envía a MT5 sin un Stop Loss definido basado en estructura de mercado (mínimo/máximo local o múltiplo de ATR).
2. **Break-Even Automático**: Cuando el precio avanza una distancia predeterminada a favor (e.g. 1R), el Stop Loss se traslada automáticamente al precio de entrada más comisiones, eliminando el riesgo residual.
3. **Circuit Breaker Diario**: Si las pérdidas acumuladas en el día alcanzan el límite configurado (e.g., 2% de la cuenta), el bot se bloquea automáticamente hasta la siguiente sesión.
4. **Respaldo de Emergencia en MQL5 (`NexusGuardian.mq5`)**: Un Expert Advisor compilado dentro del propio terminal MetaTrader 5 que actúa como guardián independiente: si el script de Python llegase a colapsar o perder energía, el EA local detecta posiciones desprotegidas y les inyecta un Stop Loss de emergencia.

---

## 9. Interacción entre Machine Learning, RAG y Gemini

| Componente | Rol en el Sistema | Latencia / Frecuencia |
|---|---|---|
| **Machine Learning (Scikit-Learn)** | **Filtro Cuantitativo Rápido**: Evalúa el vector numérico de 50+ features normalizadas para aprobar o rechazar la entrada en milisegundos. | Tiempo real (< 15 ms por vela). |
| **RAG (Retrieval-Augmented Generation)** | **Motor de Recuperación de Contexto**: Busca en la base de datos de auditoría histórica, reglas del manual de trading y noticias macroeconómicas los fragmentos relevantes. | Bajo demanda / Monitoreo periódico. |
| **Gemini LLM (Google AI)** | **Razonamiento Semántico y Asistente**: Sintetiza el contexto recuperado por el RAG, genera explicaciones legibles de por qué se tomó o rechazó un trade y atiende consultas analíticas del usuario. | Segundos (Análisis contextual y reportes). |

### Flujo de Interacción:
1. El motor cuantitativo y el filtro ML procesan la señal matemática.
2. Cada decisión se guarda con su vector de confirmaciones en la tabla `audit_log` de PostgreSQL.
3. Cuando el usuario interactúa con el módulo de consulta o se solicita un diagnóstico de sesión, el sistema **RAG** extrae las auditorías relevantes, el estado de las noticias y las reglas de estrategia.
4. Este contexto se ensambla en un prompt estructurado enviado a la **API de Gemini**, la cual retorna una explicación analítica fundamentada sobre el desempeño del bot.

---

## 10. Implementación del RAG y Fuentes de Datos

```
[Fuentes de Datos] ──► [Extracción & Indexación] ──► [Búsqueda por Relevancia] ──► [Inyección en Prompt] ──► [Gemini LLM]
- Historial de Trades                                                           
- Auditoría de Señales                                                          
- Reglas de Estrategia                                                          
- Noticias Financieras                                                          
```

### Fuentes de Datos Utilizadas por el RAG:
1. **Base de Datos de Auditoría de Señales (`audit_log`)**: Registra cada vela analizada con los scores de confluencia, features de indicadores y motivos de rechazo/aprobación.
2. **Historial de Órdenes y Ejecución (`trades_history`)**: Precios de entrada, salida, slippage, comisiones, PnL y setup atribuido.
3. **Base de Conocimiento de Reglas de Trading**: Definición formal de cada setup (`breakout`, `liquidity_sweep_reversal`, `swing_reversal`), condiciones de volumen y políticas de riesgo.
4. **Servicio de Noticias y Calendario Económico (`bot/news_service.py`)**: Eventos de alto impacto (FOMC, IPC, tasas de interés) y feriados bancarios.

### Beneficios Técnicos:
- **Cero Alucinaciones**: El modelo de lenguaje no "inventa" estadísticas; responde basándose exclusivamente en los registros reales almacenados en la base de datos local.
- **Trazabilidad Total**: Cualquier respuesta generada por la IA puede contrastarse con el ticket del trade en MT5.

---

## 11. Gestión de API Keys y Resiliencia a Fallos

1. **Gestión de Secretos**:
   - Las credenciales sensibles (tokens de acceso al Web Dashboard, credenciales de base de datos PostgreSQL, API Keys de Gemini) se administran exclusivamente mediante variables de entorno en archivos `.env` gestionados por `python-dotenv`.
   - El archivo `.env` está estrictamente excluido del control de versiones mediante `.gitignore`.
2. **Resiliencia de Conexión y Backoff Exponencial**:
   - En las llamadas a APIs externas se configuran `timeouts` explícitos (e.g. 10s) para evitar bloqueos del hilo principal.
   - Manejo de excepciones de red con reintentos progresivos (*exponential backoff*).
   - En caso de indisponibilidad de la API de Gemini, el trading cuantitativo no se interrumpe, garantizando alta disponibilidad del sistema de ejecución.

---

## 12. Estrategia de Pruebas y Cobertura

El proyecto cuenta con una suite automatizada desarrollada en `pytest` ubicada en el directorio `tests/`:

1. **Pruebas Unitarias de Confluencia (`test_confluence.py`)**: Valida que los detectores de patrones identifiquen correctamente rupturas y giros con datos sintéticos y que no generen señales falsas ante velas incompletas.
2. **Pruebas de Motor de Riesgo y Ejecución (`test_risk_and_execution.py`)**:
   - Verificación de que el cálculo del tamaño de lote nunca exceda el riesgo máximo por operación.
   - Comprobación del bloqueo inmediato del Circuit Breaker al acumular pérdidas.
   - Verificación del comportamiento del Trailing Stop y Break-Even.
3. **Pruebas del Filtro ML (`test_ml_filter.py`)**: Verifica que la matriz de características generada en vivo coincida exactamente con las columnas esperadas por el modelo serializado en `.joblib`.
4. **Pruebas de Confirmación Multi-Timeframe (`test_timeframe_confirmation.py`)**: Asegura que el bot no ejecute señales en M1 si el marco temporal superior (M15/H1) está en contra de la dirección.
5. **Pruebas de Seguridad MT5 (`test_mt5_safety.py`)**: Garantiza que las llamadas a la API de MT5 validen slippage y tipos de órdenes antes del envío.

---

## 13. Métricas Técnicas y Financieras

### Métricas de Machine Learning:
- **Precision / Valor Predictivo Positivo**: Porcentaje de señales aprobadas por el modelo que efectivamente alcanzaron el Take Profit.
- **Brier Score / Log-Loss**: Calibración de la probabilidad predicha frente a la ocurrencia real del evento.
- **Reducción de Falsos Positivos**: Comparativa del Win Rate con y sin el filtro de ML activo.

### Métricas de Trading y Portfolio:
- **Win Rate (%)**: Proporción de operaciones ganadoras sobre el total de cerradas.
- **Profit Factor**: Relación entre la ganancia bruta acumulada y la pérdida bruta acumulada ($\text{Gross Profit} / \text{Gross Loss}$).
- **Expected Payoff (Esperanza Matemática)**: Beneficio promedio esperado por cada trade ejecutado.
- **Max Drawdown (%)**: Caída máxima desde el pico de capital más alto.
- **Slippage Promedio**: Diferencia entre el precio solicitado por el algoritmo y el precio de llenado ejecutado por el broker.

---

## 14. Optimizaciones de Rendimiento y Concurrencia

1. **Singleton de Conexión en `ExchangeClient`**: Se eliminaron las conexiones duplicadas al terminal MT5. Un único cliente gestiona el canal IPC de forma sincronizada con bloqueos (`threading.Lock`), evitando bloqueos de sockets en el broker.
2. **Coordinador Global de Señales (`PortfolioSignalCoordinator`)**: Resuelve la condición de carrera (*race condition*) cuando dos símbolos (e.g. BTC y EURUSD) generan señales simultáneas en la misma vela. El coordinador recopila todos los candidatos de la ventana temporal, los rankea por score y ejecuta únicamente el de mayor calidad.
3. **Custom Hooks y Polling Inteligente en Frontend**:
   - En lugar de saturar el backend con peticiones descontroladas, los Custom Hooks de React gestionan intervalos de refresco optimizados con abort controllers para cancelar peticiones pendientes cuando se cambia de vista.
4. **Gráficos Renderizados en Canvas**: Uso de `lightweight-charts` para renderizar el historial de velas en un canvas HTML5 de bajo consumo de memoria en lugar de nodos DOM pesados.

---

## 15. El Problema Técnico Más Difícil y su Solución

### El Desafío: *Lookahead Bias* y Desalineación Temporal Multi-Timeframe (M1 / M5 / M15 / H1)
**El Problema**:
Al trabajar con múltiples marcos temporales (scalping en M1 con confirmación de tendencia en M15 y H1), un error común y crítico es consultar la vela de M15 o H1 que todavía se está formando. En backtesting esto genera resultados falsamente perfectos porque se conoce el cierre antes de que ocurra (*Lookahead Bias*). En producción en vivo, genera señales inestables que se cancelan a mitad de vela.

**La Solución Implementada**:
1. Se programó el extractor de MT5 para **excluir explícitamente la vela en formación (índice 0 vivo)** en todos los marcos superiores (M5, M15, H1, H4), consumiendo únicamente la última vela completada y cerrada (índice 1).
2. Para el gatillo en M1, se diseñó la regla de confirmación estructural: el precio debe cerrar la vela de M1 para validar el patrón y exigir una confirmación de desplazamiento en M5 cerrada antes de habilitar la confluencia.
3. Se escribió una prueba automatizada específica (`test_timeframe_confirmation.py`) que valida matemáticamente la inexistencia de fuga de datos futuros.

---

## 16. Decisiones Técnicas Clave Tomadas por el Autor

1. **Adopción de DTOs Fuertemente Tipados**:
   - *Decisión*: Crear contratos de datos compartidos entre frontend y backend (`audit.types.ts`, `bot.types.ts`, `market.types.ts`).
   - *Justificación*: Evitó discrepancias de tipos en tiempo de ejecución y permitió refactorizar endpoints sin romper componentes de la interfaz.
2. **Uso de un Servidor Embebido Ligero en lugar de Frameworks Pesados**:
   - *Decisión*: Implementar `WebDashboardHandler` sobre `http.server` y `socketserver.ThreadingMixIn`.
   - *Justificación*: Minimiza el consumo de memoria RAM y CPU en el servidor VPS de trading, garantizando que los recursos del procesador estén dedicados a la baja latencia del bucle de mercado.
3. **Filtro ML como Veto Probabilístico en vez de Generador de Órdenes**:
   - *Decisión*: El modelo de ML no genera órdenes por su cuenta; actúa como un filtro supervisor sobre las reglas determinísticas de confluencia.
   - *Justificación*: Previene operaciones erráticas en regímenes de mercado nunca antes vistos y asegura que cada operación cumpla con las reglas estructurales de liquidez y gestión monetaria.
4. **Modo PAPER con Ledger Independiente por Cuenta**:
   - *Decisión*: Aislar el balance y el historial de simulaciones PAPER en registros independientes en base de datos.
   - *Justificación*: Permite ejecutar experimentos de supervivencia de cuentas pequeñas (e.g. $10 USD) con métricas limpias y reproducibles sin contaminar las estadísticas de corridas previas.

---

> 💡 **Consejo para la Sustentación**: Al responder ante el evaluador, mantén una postura serena y técnica. Utiliza términos como *"desacoplamiento por capas"*, *"contratos tipados con DTOs"*, *"normalización por ATR para evitar sobreajuste"*, *"validación cronológica sin lookahead bias"* y *"gestión de riesgo en aduanas determinísticas"*. Eso demostrará madurez en ingeniería de software.
