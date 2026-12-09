# 75 — Adaptive Session Profit Protection

## 1. Diseño del Esquema Adaptativo (`P7 — Hybrid Supervisor Completo`)

En lugar de un porcentaje fijo único, `PortfolioProfitSupervisor` combina:

1. **Escalones adaptativos por nivel de beneficio neto (`adaptive_tiers`):**
   - `$35 – $60`: trailing `25%` (deja respirar el arranque de la sesión).
   - `$60 – $90`: trailing `20%`.
   - `$90 – $120`: trailing `15%`.
   - `>= $120`: trailing `12%` (protege agresivamente ganancias excepcionales como los `$129.10` observados).
2. **Ajuste por volatilidad intradía (`avg_atr_pct`):**
   - Si el ATR promedio supera `0.004`, otorga `+15%` de holgura relativa (tope `40%`) para no ser barrido por ruido de alta volatilidad.
3. **Ajuste por correlación (`dominant_cluster_count > 2`):**
   - Multiplica el trailing efectivo por `0.80` cuando más de 2 posiciones comparten el mismo bucket direccional.
4. **Acciones preventivas antes del cierre global:**
   - **`TIGHTEN_PROTECTION`**: si hay ganadoras sin Break-Even (`unprotected_floating_usd >= 0.5 * activation_usd` o `drawdown >= 10%`), ordena protegerlas en BE (habría evitado el `55.9%` de giveback de `EURUSDm` `791909859`).
   - **`TAKE_PARTIAL`**: al cruzar `partial_trigger_usd` (`$75`), coordina un parcial (`35%`) en las 2 mayores ganadoras para consolidar realizado sin afectar el `flow_adjusted_peak_usd`.
   - **`BLOCK_NEW_ENTRIES`**: bloquea nuevas entradas al superar `12%` de giveback desde pico o saturación de clúster.
   - **`CONDITIONAL_CLOSE_ALL`**: cierre condicionado de todas las posiciones abiertas tras `confirmation_ticks = 2` consecutivos por debajo de `trailing_floor_usd`.
5. **Persistencia ante reinicios (`state_path`):**
   - Guarda `flow_adjusted_peak_usd`, `trailing_floor_usd`, `armed` y `peak_updated_at_utc` en JSON atómico, validado con `test_state_persistence_survives_restart`.
