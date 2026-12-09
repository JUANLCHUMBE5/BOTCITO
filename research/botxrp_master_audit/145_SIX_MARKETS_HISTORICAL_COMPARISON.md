# 145 — Comparación Histórica de los Seis Mercados (1–4 Dic 2026)

**Fuente:** PostgreSQL `127.0.0.1:5433/trading_bot` (`mode='demo'`) + `logs/bot.log`

---

## 1. Actividad y PnL por Mercado (1–4 de Diciembre 2026)

| Mercado | 1 Dic (Cierres / PnL) | 2 Dic (Cierres / PnL) | 3 Dic (Cierres / PnL) | 4 Dic (Cierres / PnL) | Lotes Pre-P0 -> Post-P0 |
| :--- | :---: | :---: | :---: | :---: | :--- |
| **USTECm** | `4` / `-$18.83` | `7` / `-$36.35` | `8` / `+$67.27` | `3` (cierres `00:55–01:01`) / `+$38.22` | `0.10–0.22` -> **0 nuevas desde `01:01`** |
| **US30m** | `1` / `-$14.57` | `10` / `-$16.07` | `1` / `+$7.90` | `3` (cierres `00:35–01:01`) / `+$31.25` | `0.06–0.12` -> **0 nuevas desde `01:01`** |
| **US500m** | `5` / `+$9.11` | `6` / `-$37.00` | `5` / `-$22.90` | `2` (cierres `00:43–01:01`) / `+$17.78` | `0.42–0.85` -> **0 nuevas desde `01:01`** |
| **XAUUSDm** | `7` / `-$24.14` | `7` / `+$39.14` | `2` / `+$11.17` | `2` (abiertas `09:30`, `12:00`) / `+$39.38` | `0.01–0.02` -> **`0.01`** (operable) |
| **EURUSDm** | `9` / `+$14.90` | `3` / `+$16.75` | `3` / `+$8.33` | `2` (`01:01:32` abierta `0.04`) / `+$5.70` | `0.14` -> **`0.04`** (operable) |
| **EURJPYm** | `5` / `-$29.26` | `11` / `+$66.53` | `5` / `-$15.01` | `4` (`08:40`, `09:22` abiertas `0.04`) / `+$10.72` | `0.12` -> **`0.04`** (operable) |

---

## 2. Diferenciación de Causas en el 4 de Diciembre (Post-`01:01`)

- **USTECm / US30m / US500m:** **Incompatibilidad de configuración vs broker** (`max_trade_volume_lots: 0.04` < `volume_min` `0.05` / `0.05` / `0.14`), NO ausencia de oportunidades ni falta de mercado.
- **EURUSDm:** **Operable** (`volume_min=0.01 <= 0.04`), abrió `0.04` a las `01:01:32`; menor frecuencia posterior por filtro de estrategia/sesión.
- **XAUUSDm / EURJPYm:** **Operables** (`volume_min=0.01 <= 0.04`), ejecutaron normalmente tras `01:01`.
- **Workers (`6/6`):** Todos activos y conectados (`mt5_connected=True`, `consecutive_failures=0`).
