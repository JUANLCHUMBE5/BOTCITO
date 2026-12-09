# 213 — BOTXRP Winning & Losing Trade Patterns

- **Hallazgo principal:** En los últimos 14 días (`684` posiciones), los mayores volúmenes corresponden a `BTCUSDTm` (`112`), `ETHUSDm` (`111`), `GBPJPYm` (`83`), `US500m` (`60`), `USTECm` (`53`), `XAUUSDm` (`48`), `EURJPYm` (`43`), `EURUSDm` (`35`), `US30m` (`33`).
- **Calidad de etiquetas:** `positions` registra `favorable_peak_pnl_usd`, `breakeven_armed`, `profit_lock_armed` y `setup_name`, pero `realized_pnl < 0` aparece en `0` filas en la ventana 14d debido a cierres `desync`, por lo que las pérdidas reales deben reconstruirse desde MT5 deals antes de extraer patrones causales.
