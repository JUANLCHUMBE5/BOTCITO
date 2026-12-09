# 150 — Análisis de Oportunidades Desaprovechadas (Viernes 4 Dic 2026)

**Fuente:** Velas reales M5/H1 del viernes 4 de diciembre de 2026 (`mt5.copy_rates_range`) + telemetría V3 Shadow en vivo (`task-4345`).

---

## 1. Amplitud Real de los Seis Mercados el Viernes 4 de Diciembre

| Mercado | Barras M5 | Apertura | Mínimo | Máximo | Cierre | Rango (Puntos / %) | Actividad Post-`01:01` |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :--- |
| **USTECm** | `263` | `27,600.10` | `26,801.85` | `27,717.85` | `26,894.61` | **`916.00 pts` (`3.32%`)** | **0 órdenes** (bloqueado por `0.04 < 0.05`) |
| **US30m** | `263` | `51,137.30` | `50,686.50` | `51,463.30` | `50,786.40` | **`776.80 pts` (`1.52%`)** | **0 órdenes** (bloqueado por `0.04 < 0.05`) |
| **US500m** | `263` | `7,400.71` | `7,276.18` | `7,411.71` | `7,296.00` | **`135.53 pts` (`1.83%`)** | **0 órdenes** (bloqueado por `0.04 < 0.14`) |
| **XAUUSDm** | `264` | `3,728.31` | `3,630.49` | `3,796.90` | `3,794.61` | **`166.41 pts` (`4.46%`)** | `2` órdenes (`0.01`) |
| **EURUSDm** | `264` | `1.08126` | `1.07894` | `1.08597` | `1.08273` | `0.0070` (`0.65%`) | `1` orden (`0.04` a `01:01`) |
| **EURJPYm** | `264` | `173.999` | `173.663` | `174.258` | `173.981` | `0.595` (`0.34%`) | `2` órdenes (`0.04`) |

---

## 2. Diagnóstico Causal (Sin Sesgo Retrospectivo)

- **Causa #1 (100% técnica/configuración):** Los tres índices (`USTECm`, `US30m`, `US500m`) movieron entre **`1.52%` y `3.32%`**, pero **ninguna señal pudo llegar a MT5** porque `execution.py:288-290` rechazó todas las entradas al chocar `max_trade_volume_lots: 0.04` contra `volume_min` (`0.05` / `0.05` / `0.14`).
- **Causa #2 (estratégica):** El motor único Champion (`zone_bos_retest`) exige ruptura + retroceso a zona; en impulsos verticales de índices sin retest, `Trend Following` y `Momentum Breakout` (en V3 Shadow) sí detectan señales causales independientes.
