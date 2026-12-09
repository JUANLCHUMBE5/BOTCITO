# 179 — V3.1B: Bitcoin Shadow, Noticias y Weekend Intelligence

**Fecha:** 2026-12-05  
**Repositorio:** `xrp-trading-bot-exp` (`v3.0-unified`)  
**Estado:** **SHADOW** (Controles de motores aprobados por Subagente B y Codex CLI; acoplado en paquete A/B)  

## 1. Evidencia Verificada
- **`BTCUSDTm` (`config/settings.json:209`):** `analysis_enabled = true`, `execution_enabled = false`, `orders_sent = 0`.
- **`CryptoIntelligenceEngine` (`crypto_intelligence.py:105`):** Operando en Shadow sobre estructura/volatilidad/liquidaciones (`orders_sent = 0`).
- **`RealTimeNewsEngine` (`news_intelligence.py:153`):** Preserva `published_at_utc` y `received_at_utc`, filtra duplicados sin doble gasto de tokens, clasifica rumores como `unverified` y mantiene `can_trigger_order_directly = False`. *(Nota Codex: `live_bridge.py:910` omite ambos timestamps en el resumen de telemetría `last_news_events`).*
- **`WeekendIntelligenceMode` (`weekend_intelligence.py:99`):** Procesó 560 barras offline con `auto_promoted = False`, `orders_sent = 0`.
- **Pytest:** `tests/test_v31_crypto_and_news.py` -> `3 passed in 2.30s`.
