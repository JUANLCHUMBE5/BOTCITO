# 59. Plan de Retiros y Reinversión Compuesta (Withdrawal & Compounding Plan)

> **Implementación verificada en:** `xrp-trading-bot-exp/backend/risk/adaptive_capital.py` (`AdaptiveCapitalManager.compute_weekly_withdrawal`).

---

## 1. Política de Retiros vs. Interés Compuesto por Etapa

Retirar utilidades demasiado pronto en cuentas de `$50–$125` estrangula el crecimiento compuesto; no retirar nunca en cuentas de `$500–$1,000+` deja el 100% del beneficio expuesto a un evento de cola. La regla implementada combina **compounding acelerado abajo** y **cosecha progresiva arriba**:

| Etapa | Equidad | Reinversión (`Compounding`) | Retiro Semanal (`Withdrawal`) | Condición de Bloqueo de Retiro |
| :--- | :---: | :---: | :---: | :--- |
| **`MICRO_CENT`** | `$50 – $125` | **`100%`** | **`0%`** | Todo se reinvierte hasta cruzar `$125` |
| **`SMALL_FOREX`** | `$125 – $220` | **`90%`** | **`10%`** | Bloqueado si `Drawdown > 2%` |
| **`GROWTH`** | `$220 – $500` | **`75%`** | **`25%`** | Bloqueado si `Drawdown > 2%` |
| **`SCALE`** | `$500 – $1,000` | **`65%`** | **`35%`** | Bloqueado si `Drawdown > 2%` |
| **`PRO`** | `>= $1,000` | **`50%`** | **`50%`** | Bloqueado si `Drawdown > 2%` |

---

## 2. Reglas Operativas del Ciclo Semanal

1. **Solo se retira sobre ganancia neta realizada semanal (`weekly_net_profit_usd > 0`)** y únicamente si la cuenta está a menos de `2%` de su High-Water Mark (`peak_equity`). Si la cuenta está en drawdown (`> 2%`), el `100%` del beneficio se destina a recuperar el pico.
2. **Ejemplo numérico (`$300` -> `GROWTH`):**
   - Semana ganadora de `+$44` (mediana `2W` al `1%`): en cierre semanal `+$22`, retiro `25% = $5.50` a billetera externa, reinversión `$16.50`.
   - Semana excepcional de `+$100`: retiro `$25.00`, reinversión `$75.00`.
3. **Ejemplo numérico (`$1,200` -> `PRO`):**
   - Semana ganadora de `+$200`: retiro `$100.00` (~`S/370`), reinversión `$100.00`.
4. **Regla de Retiro de Capital Inicial:** Al alcanzar `$600` desde `$300` (o duplicar cualquier cuenta `>= $200`), se ejecuta un retiro extraordinario del `50%` del excedente para recuperar el capital semilla y operar desde entonces con *"house money"*.
