# 240 — BOTXRP Experimental Training Readiness V2

- **Veredicto RAG (`rag_trade_memory.json`, `581` entradas):** Mantener intacto en operativo; elegible para depuración experimental.
- **Veredicto ML por instrumento:**
  - `USTECm` (`52`), `US500m` (`59`), `XAUUSDm` (`48`), `EURJPYm` (`43`), `EURUSDm` (`35`), `US30m` (`33`), `BTCUSDTm` (`110`): muestras insuficientes para entrenamiento individual robusto; usar entrenamiento **global / por familia** con *Purged CV* y embargo temporal una vez completado el mapeo causal de `trades`.
