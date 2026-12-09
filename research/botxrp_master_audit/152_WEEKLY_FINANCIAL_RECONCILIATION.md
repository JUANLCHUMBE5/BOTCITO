# 152 — Reconciliación Financiera Semanal (30 Nov – 4 Dic 2026)

**Fuentes:** PostgreSQL (`trades`, `mode='demo'`) + `mt5.history_deals_get(2026-12-01, 2026-12-05)`.

---

## 1. Resumen Semanal en PostgreSQL (`521` Cierres, PnL Neto `+$119.76`)

| Fecha | Cierres Automáticos / Gestión | Cierres Manuales (`mt5_manual_client_close`) | Desync (`exchange_desync_closed`) | PnL Neto Día (PG) |
| :--- | :--- | :---: | :---: | :---: |
| **2026-11-30** | `partial_tp` / `profit_lock` / invalidaciones (`+$95.46` resto) | `0` | `209` (`-$96.84`) | **`-$1.38`** |
| **2026-12-01** | `mt5_stop_loss`, `partial_tp`, `indices_market_close` | `0` | `45` (`-$72.48`) | **`-$80.72`** |
| **2026-12-02** | `mt5_stop_loss`, `partial_tp`, `rollover`, `invalidations` | `0` | `9` (`-$0.89`) | **`+$23.43`** |
| **2026-12-03** | `partial_tp` (`+$82.04`), `indices_close` (`+$34.61`), `SL` (`-$61.31`) | `0` | `0` | **`+$35.38`** |
| **2026-12-04** | `mt5_take_profit` (`+$46.21`), `short_partial` (`+$17.63`), `SL` (`-$8.32`) | `11` (`+$87.53`) | `0` | **`+$143.05`** |
| **Total Semana** | — | `11` (`+$87.53`) | `263` (`-$170.21`) | **`+$119.76`** |

---

## 2. Verificación Directa en MT5 (`1–4 Dic 2026`)

- **`mt5.history_deals_get` (`1–4 Dic`):** `355` deals, **profit bruto = `+$240.25`**, **comisiones = `$0.00`**, **swap = `$0.00`**.
- **Balance actual verificado en MT5 (`480694529`):** **`$330.61`**, Equity **`$330.61`**, Margen usado **`$0.00`**.
