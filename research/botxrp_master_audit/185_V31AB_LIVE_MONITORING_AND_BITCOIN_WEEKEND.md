# 185 — V3.1A/B Live Monitoring & Bitcoin Weekend (Evidencia Real)

- **Fecha:** 2026-12-05 14:25 -05:00
- **Estado operativo general:** `PID 25888` activo desde `10:49:56`, Dashboard `http://localhost:8082/api/status` `HTTP 200`.
- **MT5 Exness Demo (`480694529`):** Balance `330.61 USD`, Equity `330.61 USD`, `0` posiciones abiertas, `0` órdenes pendientes.
- **Métricas de latencia (`logs/bot.log`, `3,243` líneas recientes):** `P50=8.21 ms`, `P95=91.32 ms`, `P99=141.68 ms`, `ERROR=0`, `WARNING=0`.

## Diagnóstico Específico de `BTCUSDTm` (Evidencia Real)

- **Cotización MT5:** Verificada (`Bid=43490.15`, `Ask=43496.55`, `Spread=640`, `Time=1796497235`).
- **Logs desde el arranque (`2026-12-05 10:49:58`):** `6,545` líneas totales hoy; **`0` menciones** a `BTC`, `CRYPTO` o `WEEKEND`.
- **Dashboard `/api/status`:** `execution_symbols = ["EURUSDm", "EURJPYm", "XAUUSDm", "USTECm", "US30m", "US500m"]`.
- **Causa exacta:** En `xrp-trading-bot` operativo, `BTCUSDTm` tiene `execution_enabled=false` (`config/settings.json:210`), pero **no** se promovieron `start_weekend_scheduler` (`main.py`) ni `analysis_enabled=true` desde `xrp-trading-bot-exp`. Por ello, los ciclos generales del bot corren sobre los 6 mercados tradicionales, pero **no hay análisis efectivo de `BTCUSDTm` en ejecución hoy**.

## Matriz de Resultados `BTCUSDTm`

| Componente | Estado Real Hoy (Operativo) | Evidencia Verificada |
| :--- | :--- | :--- |
| Cotización MT5 (`BTCUSDTm`) | **ACTIVO** | `Bid=43490.15 / Ask=43496.55 / Spread=640` |
| Worker de Bitcoin / Frecuencia | **INACTIVO en operativo** | `0` líneas `BTC`/`CRYPTO` en `6,545` líneas de `logs/bot.log` hoy |
| Análisis MTF (`H4, H1, M15, M5`) | **NO EJECUTADO hoy** | Sin worker activo de `BTCUSDTm` en `xrp-trading-bot` |
| Tendencia, volatilidad, liquidez, régimen | **NO EJECUTADO hoy** | Sin registros en `logs/bot.log` |
| 6 Estrategias (`Zone BOS`, `Trend Following`, `Momentum`, `Reversal`, `Scalping`, `SMC/ICT`) | **IMPLEMENTADAS (no activas en BTC hoy)** | `0` señales `LONG`/`SHORT` de `BTCUSDTm` hoy |
| Entradas hipotéticas / Shadow BTC | **0 registros hoy** | `orders_v3=0`; `WeekendIntelligenceMode` no iniciado en `main.py` operativo |
| RAG, ML y Noticias sobre BTC | **NO EJECUTADO sobre BTC hoy** | RAG (`581` arquetipos) cargado para los 6 mercados principales |
| Cuentas virtuales (`V3.1C/D`) | **CONGELADAS (`enable_v31c_tx=False`)** | Desactivadas por restricción obligatoria |
| `WeekendIntelligenceMode` | **IMPLEMENTADO en `-exp` (no activo en operativo)** | Pendiente de promoción si se autoriza en el futuro |
