# 190 — US Market 23h Trading Impact & Session Intelligence

- **Fecha de corte:** 2026-12-05

## 1. Cronología Oficial Verificada
- **Lanzamiento programado Bolsas Cash 23/5 + SIPs (CTA/UTP):** **Domingo 6 de diciembre de 2026 a las 9:00 p.m. ET** (primer *trade date* completo: **lunes 7 de diciembre de 2026**). Participan **Nasdaq** (`SR-Nasdaq-2025-109`, aprobada SEC 10 abr 2026), **NYSE Arca**, **Cboe EDGX**, **MEMX** y **24X**.
- **DTCC/NSCC Clearing 24x5:** Efectivo desde **29 de junio de 2026**.
- **CME Group:** Futuros de índices ya operan ~23/5; derivados cripto 24/7 efectivos desde **29 de mayo de 2026**.
- **Sesión Nocturna Cash:** `9:00 p.m. – 4:00 a.m. ET` (pausa diaria `8:00 – 9:00 p.m. ET`), solo órdenes *limit* (±20% bandas estáticas), sin opciones 23/5.

## 2. Impacto en los 7 Mercados de BOTXRP (Exness MT5)
- **`USTECm`, `US500m`, `US30m`:** Ya replican futuros CME (~23/5, pausa `21:55–23:05 UTC` invierno / `4:55–6:05 p.m.` Perú). Impacto moderado/alto en microestructura nocturna (`9:00 p.m.–4:00 a.m. ET`) por *price discovery* paralelo con cash/ETFs (`QQQ`, `SPY`), especialmente en `USTECm`.
- **`XAUUSDm`, `EURUSDm`, `EURJPYm`:** Sin cambio de horario; impacto indirecto por transmisión continua *risk-on/risk-off* en madrugada ET.
- **`BTCUSDTm`:** 24/7 sin cambios; menor brecha entre semana frente a ETFs/acciones cripto, pero persiste riesgo de gap en fin de semana.

## 3. Comparativa Exness vs Interactive Brokers (Perú, $50–$1,000 USD)
- **Exness (Exness (SC) Ltd, FSA SD025):** Depósito desde `$10`, soporte **MT5 nativo**, acceso a los **7 CFDs**, fondeo local PEN/USDT sin comisión SWIFT.
- **Interactive Brokers (SEC/FINRA/SIPC $500k):** Superior en seguridad institucional y acciones/ETFs reales 23/5, pero con `$50–$1,000` queda limitado a **Cuenta Cash** (T+1, sin CFDs, sin futuros, sin MT5 nativo) y transferencias SWIFT (~$30–$50) penalizan montos pequeños.
