# 158 — Crypto Intelligence Engine, Real-Time News Engine & Weekend 24/7

**Módulos experimentales implementados en `xrp-trading-bot-exp`:**
- `backend/v3/crypto_intelligence.py` (`CryptoIntelligenceEngine`)
- `backend/v3/news_intelligence.py` (`RealTimeNewsEngine`)
- `backend/v3/weekend_intelligence.py` (`WeekendIntelligenceMode` con calendario 24/7 para BTC)
- Conectados en `backend/v3/live_bridge.py` (`V3LiveBridge`)

---

## 1. `CryptoIntelligenceEngine` (BTC 24/7 en Shadow)
- Separa estrictamente `ExternalCryptoMetrics` (spot, volumen 24h, Open Interest, Funding Rate, liquidaciones 1h) de `ExnessCFDSnapshot` (Bid/Ask, spread, `volume_min`, `contract_size` ejecutables en Exness).
- Detecta cascadas de liquidaciones (`LONG_SQUEEZE_DOWN`, `SHORT_SQUEEZE_UP`), sesgo de funding, base CFD vs spot y movimientos anormales (`>= 2%`), con `orders_sent = 0`.

## 2. `RealTimeNewsEngine` (7 Mercados)
- Clasifica fuentes (`TIER_1_OFFICIAL`, `TIER_2_INSTITUTIONAL`, `UNVERIFIED_RUMOR`), impacto (`CRITICAL..LOW`), símbolos afectados y sentimiento, preservando `published_at_utc`.
- Deduplica eventos para ahorrar tokens Groq (`max_groq_tokens_per_hour`) y genera alertas Telegram, con invariante estricto **`can_trigger_order_directly = False`** (nunca opera solo por sentimiento).

## 3. `WeekendIntelligenceMode` (Calendario por Instrumento)
- `is_market_closed(symbol="BTCUSDTm")` -> `False` (24/7 activo en Shadow).
- Los 6 mercados CFD (`USTECm`, `US30m`, `US500m`, `XAUUSDm`, `EURUSDm`, `EURJPYm`) ejecutan análisis histórico y preparación de reapertura offline durante `Vie 22:00 UTC -> Dom 22:00 UTC`.
