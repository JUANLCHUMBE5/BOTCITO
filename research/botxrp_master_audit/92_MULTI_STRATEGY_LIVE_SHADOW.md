# 92 — Multi-Strategy Live Shadow (`Champion` vs `Router TF+ZBR`, `P_Core3+P7` y `V2.1`)

> **Entorno de ejecución:** Exclusivamente en `xrp-trading-bot-exp` (cero órdenes enviadas a MT5, sin modificar `xrp-trading-bot` ni `task-3754`).  
> **Disponibilidad MT5 Read-Only:** Al consultar `MetaTrader5.initialize()`, el terminal devolvió `(-10003, 'IPC initialize failed, MetaTrader 5 x64 not found')` (terminal MT5 cerrado en el host). Por ello, la prueba simultánea se ejecutó sobre el **último bloque OOS no tocado (`2026-11-01 .. 2026-12-01`)** de `data/training/raw/*.csv.gz`.  
> **Script reproducible:** [`run_91_92_v21_shadow.py`](../../../xrp-trading-bot-exp/research/backtester_v4/run_91_92_v21_shadow.py)  
> **Snapshot JSON:** [`V21_91_92_SNAPSHOT.json`](../../../xrp-trading-bot-exp/research/botxrp_master_audit/V21_91_92_SNAPSHOT.json)  
> **Condiciones idénticas:** Equity inicial `$500.00`, riesgo base `1.0%`, simulación M1 pesimista (SL antes que TP), costo `spread_pct + 0.0001` (1 bp slippage), veto `cost_r >= 0.45`.

---

## 1. Comparativa Simultánea en Bloque OOS Reciente (`2026-11-01 .. 2026-12-01`)

| Estrategia / Stack | Mercado | `n` | `WR%` | `PF` | `Exp (R)` | `Sum (R)` | `Equity Final` | `MDD%` | `MFE` | `MAE` |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `Champion_TOP6` (`C0_ZBR_Actual`) | `TOP6` | 819 | 47.5% | 0.65 | -0.152R | -124.29R | `$138.66` | 72.7% | 0.97R | -0.69R |
| `Champion_PCore3` (`C0_ZBR_Actual`) | `P_Core3` | 398 | 54.0% | 0.67 | -0.158R | -62.87R | `$262.46` | 49.0% | 1.05R | -0.75R |
| `Router_TF_ZBR_TOP6` | `TOP6` | 81 | 51.9% | 1.43 | +0.209R | +16.96R | **`$599.71`** | 7.1% | 1.58R | -0.75R |
| **`Router_TF_ZBR_PCore3`** | `P_Core3` | 61 | **52.5%** | 1.59 | **+0.273R** | **+16.63R** | `$587.28` | 7.4% | 1.64R | -0.73R |
| **`PCore3_P7`** (`Router + P7`) | `P_Core3` | 51 | 49.0% | **1.60** | +0.272R | +13.88R | `$576.64` | 7.4% | 1.61R | -0.75R |
| **`V21_Calibrated_NoRAG`** (`ACM_Cal + P7`) | `P_Core3` | 54 | 50.0% | 1.53 | +0.246R | +13.30R | `$561.91` | **6.3%** | 1.60R | -0.74R |
| `V21_Calibrated_RAG30` (`+ RAG n_eff>=30`) | `P_Core3` | 54 | 50.0% | 1.53 | +0.246R | +13.30R | `$561.91` | **6.3%** | 1.60R | -0.74R |

> **Nota sobre `V21_Calibrated_RAG30`:** En la ventana OOS de 1 mes (`n = 54`), ningún contexto alcanzó `n_eff >= 30`, por lo que `RAG 24D` se abstuvo en el **100%** de las señales (`0` vetos destructivos en frío), replicando exactamente a `V21_Calibrated_NoRAG`.

---

## 2. Separación del Efecto Marginal de Cada Módulo (OOS)

1. **`Champion` → `Router TF+ZBR (TOP6)`:** Elimina sobre-trading en horas tóxicas y motores sin ventaja (`819 → 81` trades), revirtiendo `-124.29R` (`PF 0.65`, `MDD 72.7%`) a **`+16.96R` (`PF 1.43`, `MDD 7.1%`, `+$224.49` vs Champion)** (`+$461.05` de diferencia en equity final).
2. **`Router TF+ZBR (TOP6)` → `P_Core3` (`USTECm, XAUUSDm, EURJPYm`):** Descarta `EURUSDm`, `US30m`, `US500m`, elevando `PF` de `1.43` a **`1.59`** y `Exp` de `+0.209R` a **`+0.273R`**.
3. **`P_Core3` → `+ PortfolioProfitSupervisor P7`:** Reduce trades expuestos (`61 → 51`) vía bloqueos de sesión tras trailing global y sube ligeramente el `PF` (`1.59 → 1.60`), con `Sum +13.88R` y `Equity $576.64`.
4. **`P_Core3 + P7` → `+ ACM Calibrado (V2.1)`:** Reduce el `MaxDD%` OOS de `7.4%` a **`6.3%`** (y en la serie completa de `27.8%` a **`17.6%`**), manteniendo `PF 1.53`, `Exp +0.246R`, `Sum +13.30R` (`$561.91`).
5. **`+ RAG 24D (n_eff >= 30, UCB95 < 0)`:** En OOS reciente se abstiene (`0` vetos); en serie completa (`91`), cuando supera `n_eff >= 30` degrada Holdout (`+10.28R → +0.76R`), confirmando que debe quedar en **Shadow logging-only**.

---

## 3. Desglose OOS por Mercado, Régimen y Sesión (`V2.1 Calibrado` vs `PCore3_P7` vs `Router_PCore3`)

### 3.1. Por Mercado (`OOS 2026-11-01 .. 2026-12-01`)
| Mercado | `Champion_PCore3` | `Router_TF_ZBR_PCore3` | `PCore3_P7` | `V21_Calibrated_NoRAG` |
| :--- | :--- | :--- | :--- | :--- |
| **`USTECm`** | `n=140, PF=0.99, -0.55R` | `n=20, WR=60.0%, PF=2.19, +9.81R` | `n=16, WR=56.2%, PF=2.01, +7.32R` | **`n=18, WR=61.1%, PF=2.21, +8.79R`** |
| **`XAUUSDm`** | `n=130, PF=0.87, -7.30R` | `n=27, WR=48.1%, PF=1.59, +7.17R` | `n=23, WR=43.5%, PF=1.57, +5.90R` | `n=23, WR=43.5%, PF=1.48, +5.27R` |
| **`EURJPYm`** | `n=128, PF=0.30, -55.02R` | `n=14, WR=50.0%, PF=0.95, -0.35R` | **`n=12, WR=50.0%, PF=1.12, +0.66R`** | `n=13, WR=46.2%, PF=0.89, -0.77R` |

### 3.2. Por Régimen (`V21_Calibrated_NoRAG` en OOS)
- **`TREND_MODERATE` (`intraday_zbr`):** `n=13, WR=61.5%, PF=2.03, Exp=+0.438R, Sum=+5.69R, MFE=1.66R, MAE=-0.64R`
- **`TREND_STRONG` (`trend_following`):** `n=41, WR=46.3%, PF=1.38, Exp=+0.185R, Sum=+7.60R, MFE=1.58R, MAE=-0.77R`

### 3.3. Por Sesión (Hora Lima, `V21_Calibrated_NoRAG` en OOS)
- **`NY_Core (08–11 Lima)`:** `n=27, WR=55.6%, PF=1.68, Exp=+0.267R, Sum=+7.22R`
- **`London_Open (05–07 Lima)`:** `n=20, WR=45.0%, PF=1.45, Exp=+0.236R, Sum=+4.73R`
- **`Asia_Evening (18–21 Lima)`:** `n=7, WR=42.9%, PF=1.33, Exp=+0.193R, Sum=+1.35R`

---

## 4. Investigación de Folds Negativos (Serie Completa `2026-08-19 .. 2026-12-01`)

En la evaluación Walk-Forward de 4 folds sobre la serie completa (`n=159` en `V21_ACM_P7_NoRAG`):
- **Folds negativos persistentes (`F1: -0.33R`, `F2: -0.28R`, `F3: -0.35R` vs `F4: +0.57R`):**
  - El calibrado `ACM_ZBR75` mejora el IS (`-0.234R → -0.188R` antes de P7; `-0.203R` con P7) y reduce el `MaxDD%` de `27.8%` a **`17.6%`**, pero no elimina los folds 1–3 (`Sept–Oct 2026`).
  - Causa confirmada: durante semanas macro de rango amplio (Sept–Oct), `H1 ADX >= 25` clasifica falsos `TREND_STRONG` tardíos para `trend_following` (especialmente en `XAUUSDm` y `EURJPYm`), mientras en noviembre (`F4` / bloque OOS) tanto `TREND_MODERATE` (`PF 2.03`) como `TREND_STRONG` (`PF 1.38`) muestran expansión limpia en las 3 sesiones (`London`, `NY`, `Asia`).
- **Conclusión operativa:** `V2.1` (`Router TF+ZBR` en `P_Core3` + `P7` + `ACM Calibrado`, con `RAG 24D` en `logging-only`) queda validado para **Shadow Live**; no se autoriza paso a `real` hasta acumular trades OOS en vivo y resolver el filtro de falsos `TREND_STRONG` en `H1`.
