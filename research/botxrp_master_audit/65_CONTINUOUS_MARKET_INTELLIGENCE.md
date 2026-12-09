# 65. Continuous Market Intelligence — Auditoría LLM/Noticias y Arquitectura Continua

> **Alcance:** Auditoría del sistema actual de noticias/LLM en `xrp-trading-bot-exp` y diseño arquitectónico de `ContinuousMarketIntelligence` para monitoreo ligero de ticks, análisis estructurado al cierre de velas (`M5`, `M15`, `H1`), detección temprana de regímenes/eventos y separación estricta entre telemetría continua y llamadas LLM costosas.  
> **Fuentes verificadas:** [`config/settings.json`](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot-exp/config/settings.json), [`news_service.py`](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot-exp/backend/services/news_service.py), [`market_news_advisor.py`](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot-exp/backend/services/market_news_advisor.py), [`llm_advisor.py`](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot-exp/backend/intelligence/llm_advisor.py), [`automatic_llm.py`](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot-exp/backend/intelligence/automatic_llm.py), [`trader.py`](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot-exp/backend/services/trader.py).

---

## 1. Auditoría Empírica del Sistema LLM y Noticias Actual

La inspección directa del código y la configuración en `xrp-trading-bot-exp` confirma los siguientes hechos verificados:

| Componente | Estado en `config/settings.json` | Proveedor y Modelo Real | Frecuencia / Trigger Real | Rol en Ejecución |
| :--- | :--- | :--- | :--- | :--- |
| **`AutomaticLLM`** (`automatic_llm.py`) | `llm_auto_enabled: false` (L35) | `llm_auto_provider: "groq"` (L36). En `llm_advisor.py`: `GROQ_MODEL` default **`qwen/qwen3.8-27b`** (o `gemini-3.5-flash-lite` / `claude-3-5-haiku-latest` si cambia proveedor). | **Bajo demanda** únicamente cuando `enabled=True` y `trading_mode == "demo"` y existe señal de entrada/salida. Cooldown global `20s`, por canal `60s`, TTL caché `20s`. | **Deshabilitado** (`ALLOW` pasivo). Cuando se activa en demo, exige aprobación para entradas (`approval_required`) y es solo asesor para salidas. |
| **`NewsService`** (`news_service.py`) | `news.enabled: true` (L82) | `provider: "us_official_rss"` (Federal Reserve `press_monetary.xml` + BEA `rss.xml`), sin LLM (scoring léxico `POSITIVE_TERMS`/`NEGATIVE_TERMS`). | `check_interval_minutes: 60` (L87). Caché interna `timedelta(minutes=60)`. `block_on_negative_news: false` (L89). | **Solo informativo**. `macro_shield_enabled: true` (`±15 min` pre/post noticia en `macro_calendar.py`). |
| **`MarketNewsAdvisor`** (`market_news_advisor.py`) | `news.enabled: true`, `notify_headlines: true` | Usa `config.llm_auto_provider` (`"groq"` -> `qwen/qwen3.8-27b`) vía `request_review_text()`. | Hilo daemon cada `interval_seconds = max(60, check_interval_minutes * 60)` = **3,600 s (60 min)**. **Solo llama al LLM si hay titulares nuevos** (`key != self._headline_key`) en las últimas 48h. | **Estrictamente fuera de la ruta de órdenes** (`advisory_only`). Escanea `1m` (3 velas) y `15m` (3 velas) únicamente una vez por hora y envía resumen a Telegram. |

### Brechas Estructurales Detectadas

1. **Ceguera entre horas (`60 min` de latencia):** `MarketNewsAdvisor._scan_markets()` solo consulta cotizaciones y velas `1m`/`15m` cada 60 minutos. Entre dos ciclos horarios, no existe ningún componente que agregue anomalías de spread, aceleración de ticks, rupturas de liquidez (`PDH/PDL`) o cambios de régimen intradía.
2. **Sin memoria de microestructura por símbolo:** El ciclo de `trader.py` (`poll_interval_seconds: 2`) evalúa reglas locales de entrada, pero no mantiene un `MarketStateBuffer` unificado de velocidad de precio, mediana móvil de spread (`spread_median_pct`), ni ratio de compresión `ATR(7)/ATR(50)`.
3. **Acoplamiento de noticias vs régimen técnico:** Si un titular de la Fed o BEA llega, el resumen en español (`max_completion_tokens=300`) se envía a Telegram pero **no actualiza un vector estructurado de contexto** ni etiqueta el estado del mercado para el router de estrategias.
4. **Cero registro contrafactual de oportunidades:** Cuando una vela cierra y hay movimiento fuerte sin trade (o con rechazo de filtro), no se guarda la oportunidad detectada ni su desenlace posterior (`MFE`, `MAE`, `net_R`).

---

## 2. Arquitectura Propuesta: `ContinuousMarketIntelligence`

El principio rector de diseño es **separación estricta de frecuencias**: **0 llamadas LLM en el hilo de ticks**; inteligencia determinística continua en memoria sobre ticks y cierres de vela, reservando el LLM (`groq` / `qwen/qwen3.8-27b` o `gemini-3.5-flash-lite`) exclusivamente para síntesis narrativa asíncrona ante eventos macro o cambios de régimen significativos.

```
[Ticks 2s / Feed MT5] ──► Layer 1: Lightweight Tick Monitor (O(1), 0 LLM)
                             ├─ Spread Ratio (spread / spread_median_200)
                             ├─ Tick Velocity & Spike Detector
                             └─ Toxic Microstructure Flag (spread > 1.85x)
                                      │
[Cierre Vela M5 / M15 / H1] ──► Layer 2: Candle-Close Analyzer (Determinístico)
                             ├─ Clasificación de Régimen (6 estados mutuamente excluyentes)
                             ├─ Compresión ATR(7)/ATR(50) & ADX(14)_H1 & ER(20)_H1
                             ├─ Proximidad a Zonas (PDH/PDL, London/NY HL, Swings H1)
                             └─ Detección de Oportunidades -> OpportunityIntelligence
                                      │
[Eventos Macro / Cambio Régimen] ──► Layer 3: Async Macro/LLM Summarizer (Bounded)
                             ├─ Trigger: nuevo titular RSS/Calendario o transición de régimen
                             ├─ Cooldown >= 15 min por evento, timeout 10s, fuera del path de órdenes
                             └─ Salida JSON estructurada + alerta Telegram
```

### 2.1 Capa 1 — Monitoreo Ligero de Ticks (`TickPulseMonitor`)
- **Frecuencia:** cada poll (`2s` en `settings.json`), complejidad `O(1)` por símbolo usando `collections.deque(maxlen=200)`.
- **Variables mantenidas en RAM:**
  - `spread_median_200`: mediana móvil del spread porcentual para detectar ensanchamientos tóxicos (`spread_ratio = spread_actual / spread_median_200 > 1.85`).
  - `tick_velocity_1m`: conteo/varianza de cambios de precio en ventana de 60s para detectar shocks antes del cierre de vela M5.
  - `fresh_quote`: validación `last_tick_age_seconds <= 60` (reutilizando la regla existente de `market_news_advisor.py`).
- **Costo computacional:** `< 0.5 ms` por ciclo para los 6 mercados; cero red externa, cero SQL síncrono.

### 2.2 Capa 2 — Análisis al Cierre de Velas (`CandleCloseIntelligence`)
Se ejecuta **únicamente** cuando cambia el timestamp de la última vela cerrada (`M5`, `M15`, `H1`) por símbolo:
1. **Clasificación de Régimen (`MarketRegime`):** `TREND_STRONG`, `TREND_MODERATE`, `COMPRESSION_SQUEEZE`, `RANGE_MEAN_REVERT`, `EXHAUSTION_EXTREME`, `NO_TRADE_TOXIC` (implementado en [`adaptive_router.py`](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot-exp/backend/signals/adaptive_router.py)).
2. **Evaluación Multi-Motor Simultánea:** evalúa los 5 motores (`scalping`, `intraday_zbr`, `trend_following`, `momentum_breakout`, `trend_reversal`) sobre datos estrictamente cerrados (`shift(1)` en HTF) y emite candidatos `EngineSignal` hacia `OpportunityIntelligence` y `AdaptiveStrategyRouter`.
3. **Actualización de Estado Compartido:** publica un `MarketIntelligenceSnapshot` inmutable consumible por el dashboard web y por los módulos de riesgo sin bloquear el loop de ejecución.

### 2.3 Capa 3 — Enriquecimiento Macro / LLM Asíncrono (`MacroEventBriefing`)
- Mantiene el patrón seguro de `MarketNewsAdvisor` (`advisory_only`, fuera de la ruta de órdenes), pero mejora la cadencia de **60 min** a **15 min** para feeds RSS oficiales (`Federal Reserve` + `BEA`) y lo vincula con `macro_calendar.py` (`macro_pre_news_minutes: 15`, `macro_post_news_minutes: 15`).
- Cuando `MarketSnapshot.macro_blocked` o `news_blocked` se activa, el `AdaptiveStrategyRouter` fuerza inmediatamente el régimen `NO_TRADE_TOXIC` sin esperar a ninguna respuesta LLM.

---

## 3. Reglas de Gobernanza y Seguridad Operativa

1. **Fail-Safe Determinístico:** si el LLM (`groq` / `gemini`) falla, tarda `> 10s` o agota cuota, `ContinuousMarketIntelligence` continúa operando al 100% con las Capas 1 y 2.
2. **Zero Look-Ahead:** todo indicador HTF (`M15`, `H1`, `H4`) usado en el cierre de vela M5 debe provenir exclusivamente de barras ya cerradas.
3. **Sin sobre-escritura de riesgo:** ningún resumen narrativo de noticias puede modificar `sl_distance`, `tp_rr` ni desactivar `macro_blocked`.
