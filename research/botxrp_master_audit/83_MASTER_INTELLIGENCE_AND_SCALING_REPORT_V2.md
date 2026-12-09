# 83 — Master Intelligence, Profit Optimization & Capital Scaling Report V2

**Fecha:** 2026-12-04 (America/Lima)  
**Orquestación:** Antigravity + 5 Subagentes Especializados + Codex CLI (`codex exec --sandbox read-only`) + 18 Skills de Notion  
**Entorno de validación:** `xrp-trading-bot-exp` (`249 passed, 0 failed` en `pytest`; bot Demo activo `task-3473` intacto en `xrp-trading-bot`)

---

## 1. Respuestas Ejecutivas Basadas en Evidencia (Preguntas 1–28)

1. **¿Por qué las ocho posiciones actuales resultaron favorables?**  
   Fueron 8 ventas (`SELL`) alineadas con un único evento sincronizado **Risk-Off** en la madrugada del 4 de diciembre (`USTECm -2.10%`, `US500m -0.97%`, `US30m -0.37%`, `EURJPYm -0.13%`, `EURUSDm -0.02%`), realizando **`+$129.10 USD`** (`+$33.21` en 5 parciales `reason=3` + `+$95.89` al cierre manual `06:01:15 UTC` con `DEAL_REASON=0`, llevando el balance de `$205.19` a `$301.08`).
2. **¿Qué observó exactamente el bot antes de entrar?**  
   Estructuras bajistas en `zone_bos_retest` sobre zonas de oferta/resistencia con momentum bajista en índices US y cruces EUR (`77` y `78`).
3. **¿Qué estrategia y versión generaron las entradas?**  
   Todas fueron abiertas y gestionadas por la instancia **pre-P0 (`task-2917`)** en modo `demo`, `strategy_mode="zone_bos_retest"`, con 20 workers y **sin tope de `0.04` lotes**. El reinicio controlado P0 (`task-3473`, `01:00:33` Lima) ocurrió **42 segundos antes** del cierre manual de MT5 (`06:01:15 UTC`) y reconcilió los 8 cierres en PostgreSQL y RAG (`568 -> 576`).
4. **¿Qué filtros aportaron valor?**  
   El filtro de sesiones (`StrictSessions ALL`) evitó `327` trades tóxicos que perdieron `-69.18R` contrafactuales en el Backtester Causal v4 (`65–70`).
5. **¿Qué papel tuvieron RAG y ML?**  
   En `config/settings.json`, `llm_auto_enabled=false`, `ml=null`, `rag=null`; `market_news_advisor` usa `groq/qwen3.8-27b` en modo `advisory_only` cada `3600s` (`us_official_rss`). RAG registró los 8 cierres (`569..576`), sin haber filtrado las entradas.
6. **¿Qué condiciones pueden reproducirse?**  
   Alineación de tendencia en `P_Core3 (USTECm, XAUUSDm, EURJPYm)` dentro de sesiones activas mediante `AdaptiveStrategyRouter` (`trend_following` + `intraday_zbr`), que logró **`WR=51.3%, PF=1.52, Exp=+0.247R`** en Holdout 30% OOS (`68–70`).
7. **¿Qué condiciones también aparecen en operaciones perdedoras?**  
   Entradas `SHORT` de `zone_bos_retest` sin filtro estricto de régimen/sesión (`n=35` histórico independiente: `WR=40.0%`, `PF=1.02`, `Mean R=-0.03R`; `SHORT`: `36.8% WR`, `-0.36R`) y exposición correlacionada simultánea.
8. **¿Cuánto beneficio corresponde al lotaje?**  
   De `+$129.10` totales sobre `$190.23` de riesgo (`risk_budget=$25/trade`, `~8%` de `$300`): **`12.5%` (`+$16.16`)** corresponde a la calidad de entrada (si se hubiera arriesgado `1%` = `$3/trade`) y **`87.5%` (`+$112.94`)** al tamaño de exposición (`56`).
9. **¿Qué resultados habrían obtenido con `0.01–0.04` lotes?**  
   - **8/8 (Teórico / Exness Standard Cent):** `+$8.14` (`0.01`), `+$16.29` (`0.02`), `+$24.43` (`0.03`), `+$32.58` (`0.04`).  
   - **3/8 (Exness Standard real, pues `USTECm`/`US30m` tienen `volume_min=0.05` y `US500m` `0.14`):** `+$2.12` (`0.01`), `+$4.24` (`0.02`), `+$6.36` (`0.03`), `+$8.48` (`0.04`).
10. **¿Qué riesgo asumió la cuenta?**  
    `$190.23` de riesgo inicial acumulado en los 8 trades (`92.7%` del balance `$205.19`) sobre un único evento Risk-Off altamente correlacionado (`USTECm↔US500m = 0.960`).
11. **¿Cuánto beneficio máximo alcanzó?**  
    Flotante bruto observado hasta `~$96.01`, y neto de sesión ajustado por flujos (parciales `$33.21` + flotante) de `$129.22` (`71–73`).
12. **¿Cuánto beneficio devolvió al mercado?**  
    En el retroceso `$96.01 -> $86.50` (`-$9.51`): `-9.91%` sobre flotante bruto, pero solo **`-7.36%`** sobre el pico neto ajustado por flujos. Históricamente, posiciones sin BE devolvieron `48%–95.7%` (`US500m 791843864`: `$12.21 -> $0.53`).
13. **¿Cuánto terminó realizando?**  
    **`+$129.10 USD`** (`+$33.21` parciales + `+$95.89` cierre `06:01:15 UTC`).
14. **¿El bot sabía que tenía aproximadamente `$96` flotantes?**  
    **No** a nivel de portafolio: `trader.py` (líneas 653–662) no actualiza `runtime.symbol_unrealized_pnl` en modo MT5 (`demo`/`real`) y las 13 posiciones en PostgreSQL tenían `profit_lock_armed = 0`.
15. **¿Existía una regla de protección global?**  
    **No.** Solo existía `profit_lock_floor` sobre PnL realizado en `entry_policy.py` para bloquear nuevas entradas, sin trailing ni cierre condicionado global.
16. **¿Qué mecanismo habría protegido mejor las ganancias?**  
    **`P7 (PortfolioProfitSupervisor + GlobalProfitTrailingEngine)`** con trailing `10%–15%` sobre beneficio neto ajustado por flujos (`92.7%` retención, `$92.28` vs `$63.96` en `P0`, `+44.3%`, `0%` salidas prematuras por parciales).
17. **¿Qué posiciones tenían potencial de continuación?**  
    `USTECm 792352301` (`+$39.73`), `US30m 791935543` (`+$22.10`) y `EURJPYm 791943842` (`+$15.53`), todas ya protegidas con BE/trailing.
18. **¿Qué posiciones mostraban invalidación?**  
    `EURUSDm 791909859` y `EURJPYm 792643191` aún no tenían BE armado y estaban expuestas a reversión si el dólar/euro rebotaba.
19. **¿Cómo mejorar la precisión de entradas?**  
    Mediante `AdaptiveStrategyRouter` (`68`) con gating por régimen, filtro estricto de sesiones, veto de conflictos direccionales, validación causal `as_of_utc <= bar_timestamp_utc`, y ratio `spread/SL`.
20. **¿Cómo aprovechar movimientos prolongados?**  
    Separar salidas por motor (`TREND_FOLLOWING`: `TP 4.5R`, `BE 1.2R`, `parcial 1.5R`, `trail 2.5*ATR`; `INTRADAY_ZBR`: `TP 3.0R`, `BE 1.0R`, `trail 2.0*ATR`), sin cerrar por tiempo fijo ni ampliar SL.
21. **¿Qué mercados son viables con `$50` o `$100`?**  
    - En **Exness Standard**: ninguno con `0.01–0.04` en índices (`USTECm/US30m vmin=0.05`, `US500m vmin=0.14`) y `XAUUSDm` excede `2%` de riesgo; solo `EURUSDm`/`EURJPYm` son operables con stops ajustados.  
    - En **Exness Standard Cent (`*c`)**: todos los pares FX y Oro son viables manteniendo riesgo `<= 1%–2%`.
22. **¿Qué probabilidad existe de alcanzar `70%–80%` de aciertos?**  
    En Holdout 30% OOS, forzar `TP=0.35R` logra `69.3%` WR pero destruye capital (`PF=0.53, Exp=-0.149R`). Es más rentable `51%–59%` WR con `PF 1.32–2.03` (`trend_following` / `intraday_zbr` en `P_Core3`).
23. **¿Qué beneficio neto puede sostenerse fuera de muestra?**  
    Con muestra real (`WR 76.27%, +0.0554R, PF 1.285`) al `1%` de riesgo en 40 días (`1,000` trades), la mediana es `+69.7%` (`$50 -> $84.9`, `$100 -> $169.7`, `0.0%` ruina). La meta `S/1,130–S/1,230` (`$305+`) en 1–2 semanas requiere **`$1,000` al `2%`** (`50%` prob. en 2 semanas) y tiene `0.0%–1.7%` prob. con `$50–$300` (`58`, `64`).
24. **¿Cómo conservar y escalar el capital?**  
    Mediante `AdaptiveCapitalManager` (`60–64`): riesgo base `1%`, techo `2%`, reducción monotónica en drawdown (`0.70 / 0.45 / 0.25 / 0.00`), Profit Lock al `+3%` diario, retiros escalonados a partir de `$125+` (`59`) y cero martingala.
25. **¿Qué componentes están listos para Demo?**  
    - **Ya integrado en Demo (`task-3473`):** P0 (`55_DEMO_DEPLOYMENT_AND_RESTART_REPORT.md`).  
    - **Hallazgo operativo urgente en Demo (`task-3473`):** `EURJPYm` pausó entradas tras `ValueError` en `execution.py:369` (`calculate_potential_loss` sin `tick_value/tick_size/jpy_usd_rate` en esa segunda llamada). **Ya corregido y validado en `xrp-trading-bot-exp`** (`execution.py:369` con guard `isinstance(raw_jpy, (int, float))`), listo como **hotfix P0** si el usuario autoriza aplicarlo a `xrp-trading-bot`.
26. **¿Qué componentes deben permanecer en Shadow Lab?**  
    `AdaptiveCapitalManager`, `PortfolioProfitSupervisor` (`P7`), `AdaptiveStrategyRouter` (`P_Core3`), `MT5ReadOnlySync` (`mt5_notion_sync.py`), `Trend Following — XAUUSD`, `ZBR optimizado — USTEC`, `SMC/ICT (49–53)`, `RAG 24D` y `ML v4`.
27. **¿Cuál es la siguiente versión candidata?**  
    **`BOTXRP V2-Shadow` (rama `exp/p0-backtester-v4` en `xrp-trading-bot-exp`)** integrando `AdaptiveCapitalManager` + `PortfolioProfitSupervisor` + `AdaptiveStrategyRouter` + `mt5_notion_sync.py` + hotfix `execution.py:369`.
28. **¿Qué evidencia respalda su integración?**  
    - `249 passed, 0 failed` en `pytest` de `xrp-trading-bot-exp`.  
    - Auditoría de **Codex CLI** (`codex exec --sandbox read-only`): validó monotonicidad anti-martingala, causalidad UTC estricta en `_is_causal()`, persistencia inmediata de `save_state()` antes de `TAKE_PARTIAL`, y enmascaramiento/sanitización en `mt5_notion_sync.py`.  
    - Backtester Causal v4 (`P_Core3 PF=1.52`, `P7` retención `92.7%`) y Monte Carlo/Block Bootstrap (`0.0%` ruina al `1%`).

---

## 2. Verificación de Respaldo y Rollback Seguro

- Respaldo `backups/pre_p0_20261204/` restaurado y verificado en directorio temporal aislado (`settings.json`, `rag_trade_memory.json`, `postgres_backup.json`, `141` archivos de código).
- **Procedimiento de rollback:** detener instancia única (`task-3473`) sin cerrar posiciones en MT5, restaurar `code_snapshot/` y `settings.json` desde `backups/pre_p0_20261204/`, y reiniciar en modo `demo`.
