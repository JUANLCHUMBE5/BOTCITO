# 64. Simulación de Crecimiento de Capital y Riesgo de Ruina (Capital Growth & Ruin Simulation)

> **Muestra empírica:** `59` cierres reales de `pg_snapshot.json` (`Win Rate = 76.27%`, `Mean R = +0.0554R`, `Stdev R = 0.5846R`, `Avg Win = +0.3279R`, `Avg Loss = -0.8205R`, `Profit Factor = 1.285`).
> **Simulaciones:** `3,000` trayectorias por configuración (`1,000` cierres ≈ `40` días), comparando **Block Bootstrap (`b = 4`)** vs. **Monte Carlo i.i.d.** (`ruina = caída <= 50%` del capital inicial).

---

## 1. Comparativa Block Bootstrap (`b = 4`) vs. Monte Carlo i.i.d. (Capital `$50`)

| Riesgo / Trade | Ruina (`b=4`) | Ruina (`i.i.d.`) | DD Mediano (`b=4`) | DD Mediano (`i.i.d.`) | `DD >= 25%` (`b=4`) | Capital Final Mediano (`b=4` / `i.i.d.`) |
| :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **`0.25%`** | `0.0%` | — | `2.9%` | — | `0.0%` | `$57.2` |
| **`0.50%`** | `0.0%` | `0.0%` | `5.8%` | `4.9%` | `0.0%` | `$65.4 / $65.7` |
| **`0.75%`** | `0.0%` | — | `8.5%` | — | `0.1%` | `$74.6` |
| **`1.00%`** | `0.0%` | `0.0%` | `11.3%` | `9.6%` | `0.7%` | `$84.9 / $85.6` |
| **`1.50%`** | `0.0%` | — | `16.6%` | — | `8.8%` | `$109.1` |
| **`2.00%`** | `0.0%` | `0.0%` | `21.6%` | `18.5%` | `31.0%` | `$139.1 / $141.5` |
| **`2.50%`** | `0.3%` | — | `26.4%` | — | `58.2%` | `$175.9` |
| **`3.00%`** | `0.6%` | `0.3%` | `31.0%` | `26.8%` | `78.8%` | `$220.4 / $226.3` |

*(Nota: Los porcentajes de drawdown y probabilidades son invariantes en escala porcentual para `$100`, `$200` y `$300` bajo sizing fraccional continuo; el Block Bootstrap `b=4` captura rachas correlacionadas y produce drawdowns ~`15%–18%` mayores que el Monte Carlo i.i.d., siendo la referencia conservadora).*

---

## 2. Zona Óptima de Operación y Veredicto

1. **Riesgo Óptimo (`0.75% – 1.50%`):**
   - A **`1.00%`**, el riesgo de ruina es **`0.0%`**, la probabilidad de `DD >= 25%` es apenas **`0.7%`** y el crecimiento mediano en 40 días es **`+69.8%`** (`$50 -> $84.9`, `$100 -> $169.7`).
   - A **`1.50%`**, el crecimiento mediano sube a **`+118.2%`** (`$50 -> $109.1`, `$100 -> $218.2`) con `DD >= 25%` aún contenido en **`8.8%`**.
2. **Zona Peligrosa (`>= 2.50%`):**
   - Al **`3.00%`**, **`78.8%`** de las trayectorias sufren un drawdown de al menos `25%` y el P90 de DD alcanza **`44.1%`**, nivel donde la recuperación psicológica y operativa suele fallar.
3. **Impacto del `AdaptiveCapitalManager`:**
   - Al combinar `1.0%–1.5%` base con reducción anti-martingala (`0.70x / 0.45x / 0.25x`) y Profit Lock (`60%`), se recorta la cola izquierda de drawdowns sin sacrificar la esperanza positiva del sistema.
