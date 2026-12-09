# 157 — Auditoría del Evento Bitcoin (2–4 Dic 2026) y Fallo de Alertas de Noticias

**Fecha:** 2026-12-04  
**Fuentes verificadas:** Web Search (NSA/CISA/ONCD + Big Tech) + MT5 Exness (`BTCUSDTm`) + `backend/services/news_service.py` + `config/settings.json`

---

## 1. Cronología Verificada del Evento (2–4 Dic 2026)

- **Hecho confirmado (2–3 Dic):** La NSA, CISA y ONCD emitieron alertas urgentes recomendando transición inmediata a **criptografía poscuántica (PQC)**, respaldadas por un comunicado conjunto de Amazon, Anthropic, Apple, Cloudflare, Google, Microsoft, OpenAI y Oracle tras revelaciones sobre avances de IA en criptoanálisis.
- **Matiz técnico (hecho vs miedo):** Las agencias aclararon que **no** existe aún un computador cuántico práctico capaz de romper ECDSA hoy, pero el horizonte de riesgo se comprimió. Desarrolladores de Bitcoin Core anunciaron propuestas formales de firmas poscuánticas para enero 2027.
- **Reacción real en Exness MT5 (`BTCUSDTm`):** Cayó desde **`61,445.85`** hasta **`44,135.34`** (`-28.17%` / `-17,310.51 USD` en 74 barras H1 del 1–4 Dic).

---

## 2. Por Qué BOTXRP No Generó Alertas

1. **Solo 2 feeds RSS macro (`backend/services/news_service.py:46-49`):** Únicamente consulta `Federal Reserve` y `BEA`, sin fuentes de criptomonedas ni ciberseguridad (NSA/CISA/CoinDesk).
2. **Frecuencia de `3600s` (`check_interval_minutes: 60`)** y `block_on_negative_news: false`.
3. **Vocabulario incompleto (`NEGATIVE_TERMS`):** No incluye `quantum`, `post-quantum`, `cryptography`, `NSA`, `CISA`.
4. **Bitcoin desactivado en vivo:** `BTCUSDTm` tiene `execution_enabled: false` en `config/settings.json` (no hay worker activo para BTC).
