# 34_ANALISIS_CAPTURAS.md — Análisis Forense de Capturas Reales de Exness Demo

## 1. Especialista responsable
- **Equipo principal:** `trade-forensics`
- **Especialistas de mercado:** `eurjpy-specialist`, `xauusd-specialist`, `ustec-specialist`, `us500-specialist`, `us30-specialist`

## 2. Objetivo
Realizar una autopsia forense rigurosa de las capturas reales de **Exness Demo** disponibles en la sesión (`EUR/JPY 2h & 30m` del `02 Dic 11:23`, `XAU/USD 1h` del `03 Dic 20:03` y `Open 5` del `03 Dic 20:04`), contrastándolas contra PostgreSQL (`DATA_SNAPSHOT.txt`) y `config/settings.json`, y dejando explícito el inventario real de capturas y los vacíos de evidencia (`datos insuficientes`).

## 3. Fuentes
- [BIG_MOVES_SNAPSHOT.txt](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/research/botxrp_master_audit/BIG_MOVES_SNAPSHOT.txt#L1-L47) (inventario de 32 capturas en `.user_uploaded`, parámetros de lotaje y simulación Standard)
- [DATA_SNAPSHOT.txt](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/research/botxrp_master_audit/DATA_SNAPSHOT.txt#L50-L77) (métricas 02–03 Dic ZBR por símbolo y sesión)
- [settings.json](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/config/settings.json#L34-L35), [L96-L108](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/config/settings.json#L96-L108), [L266-L301](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/config/settings.json#L266-L301), [L528-L552](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/config/settings.json#L528-L552)
- Evidencia visual auditada de la sesión en Exness Demo:
  1. `EUR/JPY 2h & 30m` (`02 Dic 11:23`)
  2. `XAU/USD 1h` (`03 Dic 20:03`)
  3. `Open 5` (`03 Dic 20:04`)

## 4. Evidencia

### 4.1 Inventario explícito de capturas en la sesión
- **Total de archivos subidos en `.user_uploaded` (verificado en `BIG_MOVES_SNAPSHOT.txt`):** **32 capturas** (en el snapshot figuran los 10 nombres de archivo más recientes: `uploaded_media_1796346355005.jpg`, `uploaded_media_1796346279969.jpg`, `uploaded_media_1_1796229191774.jpg`, `uploaded_media_0_1796229191774.jpg`, `uploaded_media_1796209780611.png`, `uploaded_media_2_1796097894340.jpg`, `uploaded_media_1_1796097894340.jpg`, `uploaded_media_0_1796097894340.jpg`, `uploaded_media_3_1796094639727.jpg`, `uploaded_media_2_1796094639727.jpg`).
- **Capturas con evidencia forense consolidada en este informe:** **3 capturas clave** (`EUR/JPY 2h & 30m` 02 Dic 11:23, `XAU/USD 1h` 03 Dic 20:03 y `Open 5` 03 Dic 20:04).
- **Vacíos explícitos de evidencia (`datos insuficientes`):**
  - Las otras 29 capturas de `.user_uploaded` no cuentan con extracción OCR/metadatos tabulados en `BIG_MOVES_SNAPSHOT.txt`.
  - `BIG_MOVES_SNAPSHOT.txt` sección 2 (`LOTES REALES ABIERTOS EN DEMO 02-03 DIC`) y sección 3 (`DISTRIBUCION DE DURACION`) llegaron vacías (`n=0`), por lo que no se puede reconstruir desde los snapshots el historial tick-a-tick ni los tickets MT5 individuales de cada captura.
  - Faltan capturas M5/M15 y velas OHLCV sincronizadas para `US500m`, `USTECm` y `US30m` en los mismos timestamps.

### 4.2 Captura #1: `EUR/JPY 2h & 30m` — `02 Dic 11:23`
- **Hechos observados en la captura:**
  - Movimiento bajista limpio desde **techo `175.45` hasta piso `174.41`** (`~104 pips` / `-0.59%`).
  - **2 ventas (SHORT) abiertas** acumulando **`+$28.24`** flotantes al momento de la captura.
  - **Bot apagado a las `11:23`** (pérdida de supervisión automática sobre trailing, BE y cierres parciales durante la fase de maduración del movimiento).
- **Cruce con PostgreSQL y configuración (`DATA_SNAPSHOT.txt`, `settings.json`):**
  - En `02–03 Dic ZBR`, `EURJPYm` cerró con `n=16`, `WR=62.5%`, `Net=+$51.52`, `PF=1.98` (`SHORT: n=11, WR=63.6%, Net=+$13.32, PF=1.43`).
  - `EURJPYm` tiene `breakeven_trigger_pct = 0.0007` (`~12 pips`) y `blocked_utc_hours = [17..22]` (`12:00–17:59` Lima).
- **Lectura forense:**
  - **Acierto:** La estructura bajista `175.45 -> 174.41` confirma que el bot sí logró entrar a favor del tramo principal y acumular `+$28.24` en 2 posiciones simultáneas.
  - **Falla operativa crítica:** Apagar el bot a las `11:23` con 2 posiciones abiertas deja la gestión dependiente exclusivamente de SL/TP fijos en el broker, impidiendo trailing estructural o protección dinámica y exponiendo el profit flotante a reversión o a `exchange_desync_closed` al reiniciar.

### 4.3 Captura #2: `XAU/USD 1h` — `03 Dic 20:03`
- **Hechos observados en la captura:**
  - Tendencia alcista multi-día de gran magnitud: **`3450 -> 3780`** (`+330 USD/oz`, `+9.57%`).
  - Captura cobrada por tramos fragmentados: **`+$10.84` parcial** y **`+$12.80` runner** (`+$23.64` combinados en el tramo visible).
- **Cruce con PostgreSQL y configuración (`DATA_SNAPSHOT.txt`, `settings.json`):**
  - En `02–03 Dic ZBR`, `XAUUSDm` fue uno de los mejores mercados: `n=9`, `WR=77.8%`, `Net=+$50.31`, `PF=2.13` (`LONG: n=8, WR=87.5%, Net=+$72.02, PF=4.17` vs `SHORT: n=1, -$21.71`).
  - En `settings.json`, `XAUUSDm` tiene `take_profit_ladder = 0.25% (50%)`, `trailing_activation_pct = 0.015` (1.5%), `trailing_distance_pct = 0.004` (0.4%) y `blocked_utc_hours = [17..22]` UTC.
- **Lectura forense:**
  - **Acierto:** En dirección LONG el bot leyó correctamente la tendencia alcista (`87.5%` WR, `PF 4.17`) y aseguró ganancia real (`+$10.84` + `+$12.80`).
  - **Sub-captura estructural:** Frente a un rally multi-día de `$330/oz`, el parcial automático a `0.25%` (`~$9/oz`) reduce a la mitad la posición demasiado pronto y el enfoque intradía M5/M15 impide sostener un runner multi-sesión (además de sufrir la ventana `Noche 18–23h Lima` donde `XAUUSDm` perdió `-$52.66` en Nov 26 – Dic 03).

### 4.4 Captura #3: `Open 5` — `03 Dic 20:04`
- **Hechos observados en la captura:**
  - **5 posiciones abiertas simultáneamente** sobre un **equity de `$219.81`**.
  - **Lotes visibles:** `0.22`, `0.01`, `0.12`, `0.14` (con 5ª posición dentro del bloque `Open 5`).
- **Cruce con configuración (`settings.json`, `BIG_MOVES_SNAPSHOT.txt`):**
  - `demo_capital_fraction = 0.5` (50% del balance libre como presupuesto base en demo) y `demo_risk_sized_lots = true`.
  - En `settings.json`, `max_simultaneous_positions = 10` y `trade_volume_lots` llega a `0.18` (`USTECm`, `US30m`) y `0.50` (`US500m`).
- **Lectura forense:**
  - **Riesgo crítico de sobre-exposición:** Abrir lotes de `0.12`, `0.14` y `0.22` simultáneamente sobre `$219.81` de equity solo es posible por el multiplicador `demo_capital_fraction = 0.5` y el apalancamiento `1:2000` de Exness Demo.
  - En una cuenta real de `$50`, `$100` o `$200`, ese perfil de lotaje equivale a arriesgar **15%–45%+ del capital por operación** y superar rápidamente el límite de ruina ante 2–3 stops correlacionados (como ocurrió en el doble golpe `EURJPYm 0.12` + `EURUSDm 0.14` de `-$47.02` el `03 Dic`).

## 5. Archivos afectados
- [BIG_MOVES_SNAPSHOT.txt](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/research/botxrp_master_audit/BIG_MOVES_SNAPSHOT.txt)
- [DATA_SNAPSHOT.txt](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/research/botxrp_master_audit/DATA_SNAPSHOT.txt)
- [settings.json](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/config/settings.json)
- Referencias de código relacionadas (solo lectura): [execution.py](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/backend/execution/execution.py), [position_evaluator.py](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/backend/services/position_evaluator.py), [risk.py](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/backend/risk/risk.py)

## 6. Consultas realizadas
- Contraste de las 3 capturas auditadas contra `DATA_SNAPSHOT.txt` (métricas ZBR 02–03 Dic y sesiones Nov 26 – Dic 03).
- Revisión de inventario de `.user_uploaded` y simulación de lotajes en `BIG_MOVES_SNAPSHOT.txt`.
- Verificación de parámetros de lotaje, parciales y horario en `config/settings.json`.

## 7. Métricas

| Captura | Timestamp | Mercado / Vista | Datos Verificados en Captura | Contraste DB (`02–03 Dic ZBR`) | Diagnóstico Principal |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **#1** | `02 Dic 11:23` | `EUR/JPY 2h & 30m` | Techo `175.45` -> Piso `174.41` (`-104 pips`); 2 ventas `+$28.24`; **bot apagado 11:23** | `EURJPYm`: `n=16`, `Net=+$51.52`, `PF=1.98` (`SHORT +$13.32`) | Entrada correcta; corte de supervisión por apagado del bot |
| **#2** | `03 Dic 20:03` | `XAU/USD 1h` | Rally multi-día `3450 -> 3780` (`+$330/oz`); cobrado `+$10.84` parcial + `+$12.80` runner | `XAUUSDm`: `n=9`, `Net=+$50.31`, `PF=2.13` (`LONG +$72.02`, `PF 4.17`) | Dirección correcta; cobro fragmentado por parcial temprano (`0.25%`) |
| **#3** | `03 Dic 20:04` | `Open 5` | Equity `$219.81`; 5 abiertas; lotes `0.22 / 0.01 / 0.12 / 0.14` | `demo_capital_fraction = 0.5`, `demo_risk_sized_lots = true` | Sobre-lotaje de Demo incompatible con cuenta real `$50–$200` |

## 8. Hallazgos

### Resultados verificados
1. **El bot sí captura dirección principal en `EURJPYm` y `XAUUSDm`,** como prueban las capturas #1 (`+$28.24` en caída de 104 pips) y #2 (`+$10.84` + `+$12.80` en rally del oro), coherente con `PF 1.98` y `PF 2.13` en PostgreSQL.
2. **La operación desatendida por apagado del bot (`02 Dic 11:23`)** rompe el ciclo de trailing/BE y explica una parte de las desincronizaciones al reiniciar.
3. **La captura `Open 5` (`equity $219.81`, lotes `0.22 / 0.01 / 0.12 / 0.14`) demuestra que el sizing actual de Demo (`demo_capital_fraction = 0.5`) enmascara un riesgo severo** que no puede trasladarse a capital real pequeño.

### Hipótesis
- **H1 (Exposición correlacionada en `Open 5`):** Es altamente probable que las 5 posiciones abiertas del `03 Dic 20:04` compartieran riesgo direccional (ej. índices US + EUR/XAU), amplificando el drawdown de la sesión nocturna (`Noche 18–23h Lima`: `MaxDD $134.51`); requiere confirmar los 5 símbolos/tickets exactos en PostgreSQL/MT5.
- **H2 (Ganancia dejada sobre la mesa en `XAUUSDm`):** Con un parcial diferido a `+1.2R` y trailing en M5/H1 (en lugar de `0.25%` fijo), el runner del rally `3450 -> 3780` habría capturado un múltiplo mayor sin aumentar el riesgo inicial.

## 9. Severidad
- **CRÍTICA (P0):** Sobre-lotaje y concurrencia de posiciones observados en `Open 5` (`0.22 / 0.14 / 0.12` sobre `$219.81` de equity).
- **ALTA (P1):** Apagado del bot con posiciones abiertas sin protocolo de cierre/protección en broker (`EUR/JPY 02 Dic 11:23`).
- **MEDIA (P2):** Cobro fragmentado en tendencias multi-día de `XAUUSDm` por parcial fijo en `0.25%`.

## 10. Limitaciones
- Solo 3 de las 32 capturas listadas en `.user_uploaded` han sido desglosadas forensemente en esta auditoría; las 29 restantes no tienen transcripción de precios/tickets en los snapshots.
- Faltan velas OHLCV M5/M15/H1 sincronizadas con los timestamps exactos (`02 Dic 11:23`, `03 Dic 20:03`, `03 Dic 20:04`) y falta el detalle de tickets abiertos en `BIG_MOVES_SNAPSHOT.txt` (sección 2 vacía) para reconciliar cada lote visible contra su `trade_id` exacto en PostgreSQL.
