# 25 — Informe Final Consolidado (17 Respuestas Verificadas)

- **Especialista responsable:** `trading-orchestrator`
- **Equipos realmente ejecutados:** 7 equipos paralelos cubriendo las **18 skills nativas de Notion** + **3 perfiles de investigación temporales** (`small-capital-optimization`, `session-trading-optimization`, `mt5-execution-specialist`).
- **Bloqueos registrados:** (1) Codex CLI `401 Unauthorized (token_revoked)` — requiere `codex logout` + `codex login`; (2) sección de volcado vivo MT5 en `DATA_SNAPSHOT.txt` vacía por concurrencia de terminal (especificaciones verificadas mediante `execution.py` + PostgreSQL real 02–03 Dic).

---

## Respuestas Directas a las 17 Preguntas Obligatorias

1. **¿Por qué está perdiendo dinero BOTXRP?**
   - **Históricamente (`-$4,638.90`):** el **95.6%** proviene de **1 solo registro corrupto** (`2026-09-01`, `mode=real`, `XAUUSDm`, `-$4,433.54`) y de la etapa vieja de 20 mercados (`paper -$287.00`). En Demo histórico (`835` cierres) está en **`+$1.28`** y en la fase actual `zone_bos_retest` (`02–03 Dic`) **está ganando `+$89.76` en Top 6** (`+$68.98` total).
   - **Fugas actuales que frenan la ganancia:** `m5_short` sin filtro `H1 EMA20` (`-$96.50` / `-5.32R`), BE prematuro en `US500m`/`US30m` (`-$68.07`), falta de bucket `EUR_EXPOSURE` (`-$47.02`), `XAUUSDm` operando de noche (`-$52.66`) y `RAG v2` inoperante (`0/68` matches).

2. **¿Qué componentes funcionan correctamente?**
   - Detección `zone_bos_retest` en `M15` y `LONG` (`+8.56R`, `+$142.02`).
   - Parcial 50% + Runner (`+$98.48` combinados en 9 posiciones).
   - Bloqueo horario de la tarde (`12:00–17:59` Perú), Escudo Macro (`MacroCalendarService`), PostgreSQL 17, Mutex de instancia única, Dashboard `:8082` y alertas Telegram.

3. **¿Qué componentes necesitan correcciones?**
   - `zone_bos_retest.py` (extender `H1 EMA20` a todos los símbolos), `position_evaluator.py` (BE/Parcial/Trailing en `R` + BE persistente post-parcial), `risk.py` (agregar `EUR_EXPOSURE` + corregir fallback JPY), `rag_memory.py` + `ml_filter.py` (corregir 69D z-score, `canonical_setup_name()`, `minimum_probability: 0.0`), `exchange_client.py` (IPC `-6` + `DEAL_REASON_*`), `main.py` (no levantar 14 workers apagados), `db_schema.py` (`position_id`/`parent_ticket`) y 9 tests legacy.

4. **¿Cuáles de los seis mercados son realmente rentables?**
   - **4 rentables verificados (02–03 Dic y 26 Nov–03 Dic):** **`XAUUSDm`** (`PF 2.13`, `+$50.31`), **`EURJPYm`** (`PF 1.98`, `+$51.52`), **`EURUSDm`** (`PF 1.77`, `+$25.08`; 8d `PF 2.11`), y **`USTECm`** (`PF 1.51`, `+$30.92`; 8d `+$59.53`).

5. **¿Cuáles requieren restricciones?**
   - **`US500m`** (`PF 0.42`, `-$59.90`) y **`US30m`** (`PF 0.76`, `-$8.17`): desactivar experimentalmente en vivo y probar solo en Shadow tras corregir BE en `R`.
   - **`XAUUSDm` y `EURJPYm`:** restringir a **Mañana (`05:00–11:59` Lima)**; además `XAUUSDm` requiere cuenta **Cent** (o `>= $500` Standard).
   - **`USTECm`:** restringir `SHORT` hasta activar filtro `H1 EMA20`.

6. **¿Qué horarios presentan mejores resultados?**
   - **Mañana (`05:00–11:59` Lima):** **`+$166.10` (`PF 1.48`, `66.5%` WR)** — picos `06:00–06:59` (`+$94.69`, `PF 4.03`) y `11:00–11:59` (`+$64.59`, `PF 2.41`).
   - **Peores:** Tarde temprana `12:00–14:59` (`-$59.63`, `0%` WR en `13–14h`), Madrugada `00:00–04:59` (`-$14.28`) y Noche para Oro/S&P (`XAUUSDm -$52.66`, `US500m -$19.12`). *(En Noche solo destaca `USTECm +$52.17`).*

7. **¿Qué estrategias tienen mayor evidencia estadística?**
   - **`zone_bos_retest` en `M15` y a favor de `H1 EMA20`** (`m15_long`: `75% WR`, `+3.63R`; `m5_long`: `+4.93R`). Como retadores en Shadow Mode: `ZBR-Clean`, `HTF-Pullback-EMA20` y `Session-ORB-ATR`.

8. **¿El RAG está mejorando realmente las decisiones?**
   - **NO todavía.** El replay causal demostró **`0/68` matches accionables (`confidence_delta = 0.0`)** en `zone_bos_retest*` por el colapso del coseno z-scored en 69D y falta de mapeo en `canonical_setup_name()`.

9. **¿El Machine Learning aporta rentabilidad?**
   - **NO todavía.** 4 de 6 modelos están desaprobados (`AUC 0.48–0.52`), el de Forex está neutralizado por `minimum_probability: 0.35`, y todos fueron entrenados en setups M1 antiguos en vez de `zone_bos_retest`.

10. **¿Es viable operar con 50 USD?**
    - **NO en cuenta Standard.** **SÍ en Exness Standard Cent** (`1%–1.5%` = `$0.50–$0.75/trade`), tras aplicar P0+P1, con expectativas realistas de `$0.30–$0.90/sesión` (crecimiento compuesto, no sueldo diario).

11. **¿Es viable operar con 100 USD?**
    - **Muy limitado en Standard** (solo `EURUSDm`/`EURJPYm` a `0.01` fijo sin parciales). **SÍ es viable en Exness Standard Cent** (`1%–2%` = `$1–$2/trade`) con los 4 mercados core.

12. **¿Qué riesgo tendría cada perfil?**
    - **`SMALL_ACCOUNT_50` (Cent):** `1.0%` (`$0.50/trade`), tope diario `-4%`, `P95_DD ~6%` (post-P1).
    - **`SMALL_ACCOUNT_100` (Cent):** `1.5%` (`$1.50/trade`), tope diario `-5%`, `P95_DD ~9%` (post-P1).
    - **`SMALL_ACCOUNT_200` (Standard sin Oro, o Cent con Oro):** **`2.0%` (`$4.00/trade`)**, `min_lot: 0.01`, tope diario `-6%` (`$12`), `P95_DD ~11.8%` (post-P1) / `26%` (sin P1).

13. **¿Qué capital sería necesario para alcanzar las metas financieras propuestas?**
    - Bajo una expectancy optimizada realista (`+0.20R/trade`, `3` trades/sesión = `+0.60R/sesión`):
      - **`$5/sesión ($10/día)`:** `$417` (@2%) / `$833` (@1%)
      - **`$10/sesión ($20/día)`:** `$833` (@2%) / `$1,667` (@1%)
      - **`$25/sesión ($50/día)`:** `$2,083` (@2%) / `$4,167` (@1%)
      - **`$50/sesión ($100/día)`:** **`$4,167` (@2%) / `$8,333` (@1%)**

14. **¿Qué mejoras deberían implementarse primero?**
    - **P0 + P1:** (1) `H1 EMA20` global + veto `m5_short` contratendencia; (2) BE/Parcial/Trailing en `R` + BE persistente post-parcial; (3) bucket `EUR_EXPOSURE` + podar `US500m`/`US30m` + horario Mañana para `XAUUSDm`/`EURJPYm`; (4) trazabilidad `position_id` + apagar 14 workers ociosos + IPC `-6`.

15. **¿Qué mejoras no conviene implementar?**
    - NO usar Martingala/grid de recuperación, NO entrenar 6 modelos ML independientes ni Deep Learning con `n=68`, NO forzar cuotas monetarias diarias, NO activar `XAUUSDm` en cuentas Standard `< $500`, y NO activar cuenta Real antes de validar P0–P2.

16. **¿Qué evidencia falta?**
    - Backtest Walk-Forward de `12–24` meses (con spread variable y costos reales) de `zone_bos_retest` + `H1 EMA20`, volcado completo de especificaciones de Exness Standard Cent (`*c`), y muestra limpia de `>= 150` trades OOS / `>= 60` trades en Demo post-P0/P1.

17. **¿Qué pruebas debemos ejecutar antes de considerar una cuenta Real?**
    - (1) `100%` pytest PASS (`0` fallos); (2) Backtest Walk-Forward (`PF >= 1.35`, `Exp >= +0.15R`, `P95_DD <= 12%` @1–2%); (3) Ablación RAG/ML (**C1 vs C2 vs C3 vs C4**); (4) `30–60` días (o `>= 100` trades limpios) en Demo con `0` fallos de BE post-parcial, `0` clusters correlacionados y Watchdog activo.
