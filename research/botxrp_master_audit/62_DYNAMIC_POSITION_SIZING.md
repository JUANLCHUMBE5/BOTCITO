# 62. Dimensionamiento Dinámico de Posiciones (Dynamic Position Sizing)

> **Implementación:** `AdaptiveCapitalManager.compute_position_size` en `xrp-trading-bot-exp/backend/risk/adaptive_capital.py`.

---

## 1. Fórmula Exacta de Lotaje Dinámico (Sin Martingala)

$$\text{risk\_pct} = \text{clamp}\Big( r_{\text{base}} \times M_{\text{dd}} \times M_{\text{score}} \times M_{\text{vol}} \times M_{\text{profit}},\; r_{\min},\; r_{\max} \Big)$$

$$\text{lots\_raw} = \frac{\text{equity} \times \text{risk\_pct}}{\text{loss\_per\_1\_lot} \times \text{cent\_scale}}$$

Donde:
- **$r_{\text{base}}$:** `min(config.base_risk_pct, stage.recommended_risk_pct)` (`1.0%` en `$50–$1,000`, `0.75%` en `>= $1,000`).
- **$M_{\text{dd}}$:** Multiplicador anti-martingala por drawdown/racha (`1.00x`, `0.75x`, `0.70x`, `0.50x`, `0.45x`, `0.25x`, `0.00x`).
- **$M_{\text{score}}$:** Calidad de señal (`>= 90 -> 1.20x`, `82–89 -> 1.00x`, `75–81 -> 0.80x`, `< 75 -> 0.60x`).
- **$M_{\text{vol}}$:** Amortiguador de volatilidad (`1.0` si `volatility_ratio <= 1.2`, si no `max(0.50, 1.2 / volatility_ratio)`).
- **$M_{\text{profit}}$:** Throttle protector (`0.50x` si la ganancia diaria ya alcanzó `+8.0%`).
- **`loss_per_1_lot`:** Calculado vía `calculate_potential_loss` (`tick_value`, `tick_size`, `contract_size`, `jpy_usd_rate`).
- **Redondeo y límites:** Redondeo hacia abajo (`math.floor`) al `volume_step` (`0.01`), validación contra `volume_min` (bloqueo si `risk_at_vmin > 3.0%`) y tope por margen libre (`<= 40%` del margen libre disponible).

---

## 2. Ejemplos Verificados con Specs Reales de `mt5_snapshot.json`

| Cuenta | Tipo | Símbolo | Entrada / SL | `setup_score` | Lote Calculado | Riesgo Real (`$`) | Riesgo Real (`%`) | Estado |
| :---: | :--- | :--- | :---: | :---: | :---: | :---: | :---: | :--- |
| `$50` | `STANDARD` | `USTECm` | `26987.35 / 27222.47` | `80.0` | `0.00` | `$11.76` (`@0.05`) | `23.5%` | **Bloqueado (`>3%`)** |
| `$50` | `STANDARD_CENT` | `EURUSDm` | `1.08136 / 1.08308` | `85.0` | `0.29` cent-lot | `$0.50` | `1.00%` | **Aprobado** |
| `$300` | `STANDARD` | `EURJPYm` | `173.758 / 174.084` | `80.0` | `0.01` | `$2.03` | `0.68%` | **Aprobado** |
| `$300` | `STANDARD` | `US500m` | `7338.95 / 7368.31` | `80.0` | `0.14` | `$4.11` | `1.37%` | **Aprobado** |
