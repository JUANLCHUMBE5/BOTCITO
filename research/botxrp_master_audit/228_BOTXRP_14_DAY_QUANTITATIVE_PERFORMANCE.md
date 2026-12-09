# 228 — BOTXRP 14-Day Quantitative Performance

- **Fuente consolidada por `position_id` (MT5 `history_deals_get`):**
  - **Últimos 14 días (`N=673`):** `Win Rate = 40.7%`, `Profit Factor = 1.17`, `Expectancy = +0.25 USD/pos`, `Neto = +165.61 USD` (`Comisiones=0.00`, `Swaps=0.00`).
  - **Últimos 7 días (`N=490`):** `Win Rate = 43.3%`, `Profit Factor = 1.15`, `Expectancy = +0.26 USD/pos`, `Neto = +125.66 USD`.
- **Conclusión:** El desempeño neto consolidado en MT5 es positivo (`PF 1.17`), pero la discrepancia con PostgreSQL (`835` `desync`) exige usar MT5 deals como fuente de verdad para evaluación cuantitativa.
