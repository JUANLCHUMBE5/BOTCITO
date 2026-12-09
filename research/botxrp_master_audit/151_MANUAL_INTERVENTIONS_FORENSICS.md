# 151 — Forense de Intervenciones Manuales (4 Dic 2026)

**Fuente:** PostgreSQL `trades` (`id 3425–3430`) + barras M5 reales de MT5 posteriores a las `18:45 UTC` (`13:45` Lima).

---

## 1. Reconstrucción Exacta de las Tres Operaciones Citadas

| Operación | Apertura | Cierre Real | Motivo Real en PG | PnL Real | Trayectoria M5 Posterior (`18:45–23:59 UTC`) | Dictamen Forense |
| :--- | :--- | :--- | :--- | :---: | :--- | :--- |
| **XAUUSDm (`793705622`, `id 3426->3427`)** | `09:30:03` `LONG 0.01` @ `3716.40` | `11:49:45` @ `3762.611` | **`mt5_take_profit` (automático)** | **`+$46.21`** | N/A (ya cerró en TP) | **No fue cierre manual;** el TP automático capturó `+46.21` pts. |
| **XAUUSDm (`794118508`, `id 3428->3430`)** | `12:00:04` `LONG 0.01` @ `3767.17` (`SL 3746.857`) | `13:45:45` @ `3760.337` | `mt5_manual_client_close` | **`-$6.83`** | `low = 3757.171` (**nunca tocó SL `3746.857`**), subió hasta **`3796.895`** (`close 3794.611`) | **Interrumpió una recuperación de `+$29.73`** (`+27.44` pts al cierre). |
| **EURJPYm (`793684245`, `id 3425->3429`)** | `09:22:04` `SHORT 0.04` @ `173.903` | `13:45:44` @ `173.963` | `mt5_manual_client_close` | **`-$1.49`** | `low = 173.903` (BE), `high = 174.029`, `close = 173.981` | **Evitó pérdida levemente mayor** (`-$1.94` al cierre / `-$3.14` en máximo), aunque tocó breakeven. |
