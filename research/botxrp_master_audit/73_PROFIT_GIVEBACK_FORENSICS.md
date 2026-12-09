# 73 — Profit Giveback Forensics

## 1. Auditoría Forense de las 13 Posiciones (`pg_snapshot.json` + `mt5_snapshot.json`)

| Ticket / Order ID | Símbolo | Lado | BE Armed | Ladder | Pico Favor (`$`) | Realizado (`$`) | Giveback (`$`) | Giveback (`%`) | Causa / Diagnóstico |
| :--- | :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :--- |
| `791843864` | `US500m` | SHORT | Sí | 0 | `$12.21` | `$0.53` | **`$11.68`** | **`95.7%`** | Devolvió casi todo el pico hasta BE SL (`7407.45`). |
| `791909859` | `EURUSDm` | SHORT | **No** | 0 | `$13.02` | `$5.74` | **`$7.28`** | **`55.9%`** | Nunca armó BE ni parcial; cerró manual a `06:01:15`. |
| `791935543` | `US30m` | SHORT | Sí | 1 | `$15.91` | `$22.10` | `$0.00` | `0.0%` | Parcial `+$7.90` + cierre manual `+$14.20`. |
| `791943842` | `EURJPYm` | SHORT | Sí | 0 | `$15.13` | `$15.53` | `$0.00` | `0.0%` | Cerró manual en su máximo (`06:01:15`). |
| `791970863` | `XAUUSDm` | LONG | Sí | 1 | `$21.48` | `$11.17` | **`$10.31`** | **`48.0%`** | Parcial `+$10.84`; el runner devolvió `~$10.31` hasta BE SL (`$0.33`). |
| `791993048` | `USTECm` | LONG | Sí | 1 | `$15.42` | `$7.83` | **`$7.59`** | **`49.2%`** | Parcial `+$7.63`; el runner devolvió `~$7.59` hasta BE SL (`$0.20`). |
| `792049653` | `US500m` | LONG | No | 0 | `$0.27` | `-$24.96` | `$25.23` | N/A | Stop loss inicial completo (`-1R`). |
| `792273459` | `US30m` | SHORT | Sí | 1 | `$14.05` | `$17.05` | `$0.00` | `0.0%` | Parcial `+$6.39` + cierre manual `+$10.66`. |
| `792352301` | `USTECm` | SHORT | Sí | 1 | `$33.95` | `$39.73` | `$0.00` | `0.0%` | Parcial `+$7.68` + cierre manual `+$32.05`. |
| `792373436` | `US500m` | SHORT | Sí | 1 | `$15.85` | `$17.78` | `$0.00` | `0.0%` | Parcial `+$7.83` + cierre manual `+$9.95`. |
| `792639936` | `USTECm` | SHORT | Sí | 1 | `$6.86` | `$6.17` | `$0.69` | `10.1%` | Parcial `+$3.41` + cierre manual `+$2.76`. |
| `792643191` | `EURJPYm` | SHORT | No | 0 | `$5.39` | `$5.00` | `$0.39` | `7.2%` | Cerró manual cerca del pico (`06:01:15`). |
| `792696983` | `EURUSDm` | SHORT | No | 0 | `$0.00` | `$0.00` | `$0.00` | `0.0%` | Abierta tras el cierre masivo (`-$1.24` en snapshot). |

---

## 2. Patrones de Pérdida de Ganancia Detectados

1. **Giveback de Runner hasta Break-Even (`48%–95.7%`):**
   - `US500m` (`791843864`), `XAUUSDm` (`791970863`) y `USTECm` (`791993048`) suman **`$29.58 USD`** de ganancia evaporada porque el trailing individual por ATR/porcentaje fue demasiado holgado frente al retroceso y terminó ejecutando el SL en Break-Even (`$0.53`, `$0.33`, `$0.20`).
2. **Ganadoras sin Break-Even (`be_armed=False`):**
   - `EURUSDm` (`791909859`) alcanzó `+$13.02` a las `00:50:17 UTC` y retrocedió hasta `+$5.74` (`-55.9%`) sin haber armado BE.
3. **Dependencia de intervención manual (`reason=0`):**
   - Sin el cierre manual de las `06:01:15 UTC` (`+$95.89` flotantes), las 8 posiciones estaban expuestas a repetir el patrón de `XAUUSDm`/`USTECm` si la sesión revertía, ya que `profit_lock_armed = 0` en todas ellas y no existía ningún supervisor global.
4. **Reinicio del proceso a las `06:00:34 UTC` (`bot_log_window.txt:262-270`):**
   - El bot se reinició 41 segundos antes del cierre manual. Cualquier estado en memoria no persistido (máximos de sesión) se habría perdido en un reinicio así sin persistencia en disco/DB.
