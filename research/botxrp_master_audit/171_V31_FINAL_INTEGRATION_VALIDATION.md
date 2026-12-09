# 171 — BOTXRP V3.1: Validación Integral de Funcionalidades y Capital Pequeño

**Fecha:** 2026-12-05  

## 1. Mercados Tradicionales, Especificaciones MT5 Reales y Lotaje Adaptativo
- Especificaciones verificadas en MT5 Demo:
  - `USTECm`: `volume_min=0.05`, `volume_max=500.0`, `volume_step=0.01`, `contract_size=1.0`, `tick_size=0.01`, `tick_value=0.01`.
  - `US30m`: `volume_min=0.05`, `volume_max=500.0`, `volume_step=0.01`, `contract_size=1.0`, `tick_size=0.1`, `tick_value=0.1`.
  - `US500m`: `volume_min=0.14`, `volume_max=1000.0`, `volume_step=0.01`, `contract_size=1.0`, `tick_size=0.01`, `tick_value=0.01`.
  - `XAUUSDm`: `volume_min=0.01`, `volume_max=200.0`, `volume_step=0.01`, `contract_size=100.0`, `tick_size=0.001`, `tick_value=0.1`.
  - `EURUSDm`: `volume_min=0.01`, `volume_max=200.0`, `volume_step=0.01`, `contract_size=100000.0`, `tick_size=1e-5`, `tick_value=1.0`.
  - `EURJPYm`: `volume_min=0.01`, `volume_max=200.0`, `volume_step=0.01`, `contract_size=100000.0`, `tick_size=0.001`, `tick_value=0.6222`.
  - `BTCUSDTm`: `volume_min=0.01`, `volume_max=200.0`, `volume_step=0.01`, `contract_size=1.0`, `tick_size=0.01`.

## 2. Validación de Capital Pequeño (`AdaptivePositionScalingEngine`, riesgo 2%, SL 10 pts)
- **$50 y $60:** `USTECm` (`0.05`, ×1), `US30m` (`0.05`, ×1), `US500m` rechazado (`min_lot_exceeds_risk_budget`, nunca forzado).
- **$90 y $100:** `USTECm` (`0.05`, ×1), `US30m` (`0.05`, ×1), `US500m` (`0.14`, ×1).
- **$330.61:** `USTECm` (`0.20`, ×4), `US30m` (`0.20`, ×4), `US500m` (`0.14`, ×1).

## 3. Inteligencia de Mercado y 10 Cuentas Virtuales
- `ContinuousMarketIntelligence`, `MultiTimeframeAnalyzer`, `LiquidityIntelligenceEngine`, `OpportunityIntelligenceEngine`, `AdaptiveStrategyRouter`, `RAG`, `ML`, `P7`: permanecen en `SHADOW` / `LOG_ONLY` sin promoción automática ni autoridad de órdenes (`orders_sent_by_v3=0`).
- **10 cuentas virtuales verificadas (`VirtualAccountEngine` v2):** `$50`, `$60`, `$90`, `$100`, `$150`, `$200`, `$300`, `$330.61`, `$500`, `$1000`.
