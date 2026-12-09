# 174 — BOTXRP V3.1: Bitcoin y Monitoreo Shadow de Fin de Semana

**Fecha:** 2026-12-05  

## 1. Estado de `BTCUSDTm` y Motores Asociados
- **Configuración (`xrp-trading-bot-exp/config/settings.json:209`):** `analysis_enabled = true`, `execution_enabled = false`, `orders_sent = 0` (`SHADOW` únicamente).
- **Cotización MT5 observada en vivo:** `bid = 41679.94`, `ask = 41686.34`, `volume_min = 0.01`, `volume_max = 200.0`, `volume_step = 0.01`, `contract_size = 1.0`, `tick_size = 0.01`.
- **Motores integrados:** `CryptoIntelligenceEngine`, `RealTimeNewsEngine` (`published_at_utc` + `received_at_utc` sin inventar fechas), `WeekendIntelligenceMode` conectado a `start_weekend_scheduler` (`auto_promoted = False`, `orders_sent = 0`).
- **Observación en vivo:** Al estar detenido el proceso operativo tras el reinicio del servidor, la observación continua de `BTCUSDTm` en Demo queda **PENDING_AUTHORIZATION** hasta reiniciar el entorno autorizado.
