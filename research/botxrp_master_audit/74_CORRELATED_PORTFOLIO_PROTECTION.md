# 74 — Correlated Portfolio Protection

## 1. Concentración por Buckets en el Snapshot `06:01:15 UTC`

Las **8 posiciones abiertas simultáneamente** antes de `06:01:15 UTC` estaban altamente concentradas en dos macro-apuestas correlacionadas (`SYMBOL_EXPOSURE_BUCKETS` en `backend/risk/risk.py`):

| Bucket Correlacionado | Posiciones Activas | Flotante al Cierre (`06:01:15`) | Parciales Previos | Exposición Conjunta |
| :--- | :--- | :---: | :---: | :---: |
| **`US_EQUITY` (`SHORT`)** | **5 posiciones:** `US30m` x2 (`791935543`, `792273459`), `USTECm` x2 (`792352301`, `792639936`), `US500m` x1 (`792373436`) | **`$69.62`** (`72.6%`) | `$33.21` | `$102.83` (`79.7%` del total) |
| **`EUR_EXPOSURE` / `JPY_CARRY` (`SHORT`)** | **3 posiciones:** `EURJPYm` x2 (`791943842`, `792643191`), `EURUSDm` x1 (`791909859`) | **`$26.27`** (`27.4%`) | `$0.00` | `$26.27` (`20.3%` del total) |
| **Total Portafolio** | **8 posiciones** | **`$95.89`** | **`$33.21`** | **`$129.10`** |

**Riesgo estructural observado:**
Aunque `reserve_portfolio_entry()` en `backend/risk/risk.py:124-136` limita el número de posiciones **desprotegidas** por bucket (`bucket_cap`), una vez que las primeras posiciones pasan a Break-Even (`is_position_protected == True`), el bot **vuelve a abrir más posiciones en el mismo bucket** (llegando a 2x `US30m`, 2x `USTECm`, 1x `US500m`, todas `SHORT` simultáneamente). Si el índice S&P/Nasdaq/Dow rebota en bloque, las 5 posiciones devuelven ganancia flotante de forma sincronizada.

---

## 2. Reglas de Protección Correlacionada (`PortfolioProfitSupervisor`)

Implementadas y validadas en [portfolio_profit.py](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot-exp/backend/risk/portfolio_profit.py):
1. **Detección de clúster dominante (`analyze_clusters`):**
   - Agrupa las posiciones abiertas por `(bucket, side)` usando `get_exposure_keys()`.
   - Cuando `dominant_cluster_count > max_cluster_positions` (por defecto `2`), activa automáticamente:
     - **`REDUCE_CORRELATION`:** propone recortar (`close_ratio = 0.50`) las posiciones redundantes de menor PnL flotante dentro del clúster, preservando el mejor runner.
     - **`BLOCK_NEW_ENTRIES`:** bloquea nuevas entradas mientras persista la saturación del bucket.
     - **Ajuste de trailing (`correlation_tighten_factor = 0.80`):** estrecha el trailing global en un `20%` (ej. de `15%` a `12%`) para proteger la ganancia conjunta frente a reversiones sincronizadas.
2. **Validación en simulación (`P6` vs `P4`):**
   - Activar la conciencia de correlación (`P6`) eleva el beneficio neto medio de `$82.33` (`P4`) a **`$84.05`** y reduce el giveback medio de `$17.22` (`17.3%`) a **`$15.50` (`15.6%`)**, mejorando la razón Profit/Giveback de `4.78` a **`5.42`**.
