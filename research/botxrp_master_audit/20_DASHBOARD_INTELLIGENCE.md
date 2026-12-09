# 20 — Auditoría y Diseño de Dashboard Intelligence (`:8082`)

**Alcance:** Inventario exacto de lo que YA existe en el dashboard actual (para evitar duplicación) + diseño técnico de paneles faltantes de alto impacto operativo.  
**Evidencia verificada:** `backend/controllers/web_server.py`, `backend/controllers/fastapi_server.py`, `backend/controllers/dashboard_queries.py`, `frontend/src/pages/DashboardPage.tsx`, `frontend/src/components/`.

---

## 1. Inventario de lo que YA Existe (No Duplicar)

### Superficie API Existente (`web_server.py` en `:8082` y espejo `/api/v2/*` en FastAPI)
- **Lectura (`GET`):** `/api/status`, `/api/symbols`, `/api/market`, `/api/ai_evaluation`, `/api/candles`, `/api/audit`, `/api/trades`, `/api/experiments`, `/api/setups/active`.
- **Control (`POST`, con Bearer token):** `/api/control` (`pause`, `resume`, `force_close`, `profile`, `strategy_mode`, `risk`) y `/api/llm_review` (`gemini`, `groq`, `anthropic`).

### Componentes UI Activos en `DashboardPage.tsx`
| Área | Componente | Qué Muestra Actualmente | Observación / Gap Menor |
| :--- | :--- | :--- | :--- |
| **Header** | `Header.tsx` | Selector de 20 símbolos, badges de posiciones abiertas, edad de tick, botones Pause/Resume, Force Close, Perfil y Modo de estrategia. | Mezcla los 6 símbolos activos con los 14 ociosos sin distinguirlos visualmente. |
| **Barra KPI** | `KpiTickerBar.tsx` | Meta progresiva (`+$50` steps), Balance/Equity (USD y `S/`), PnL Hoy, Operaciones Hoy (W/L), Win Rate %, Estado de Riesgo (`open / 10 Posiciones` y régimen). | **Bug menor:** el denominador `/ 10` está hardcoded en lugar de leer `max_simultaneous_positions`. |
| **Gráfico** | `CandleChart.tsx` | Velas multi-TF (`1m`..`1d`), overlays de posiciones abiertas y `institutional_setups`. | Funcional; no requiere reconstrucción. |
| **Pestañas Inferiores** | `PositionsTable`, `TradesHistoryTable`, `SymbolPerformance`, `AuditLogTable` | 4 tabs: Posición Activa, Historial de Operaciones, Rendimiento por Activo, Auditoría IA. | `ExperimentsTable.tsx` **ya existe en el repo** junto con `useExperimentLeaderboard.ts` y `/api/experiments`, pero **no está montado** en `DashboardPage.tsx`. |
| **Sidebar Derecho** | `AIEnginePanel.tsx`, `TechAnalysisPanel.tsx` | Score gauge (0-100), confianza, setup detectado, razones de aprobación/rechazo, botones de revisión LLM manual, noticias de mercado, indicadores técnicos. | No expone salud/estadísticas del filtro ML ni de la memoria RAG. |
| **Footer** | `Footer.tsx` | Última actualización, intervalo de polling, estado `mt5Connected` (binario) y `tickAgeSeconds`. | No muestra historial ni conteo de errores IPC (`-6`, reconexiones, desync). |

---

## 2. Paneles Faltantes de Inteligencia Operativa (Diseño Propuesto)

Todos los paneles propuestos se integran como **extensiones del layout existente** (nuevos tabs en `bottom-tabs-panel` o tarjetas compactas en `workspace-sidebar` / `KpiTickerBar`) consumiendo nuevos métodos en `DashboardQueries` (reutilizados automáticamente por `:8082` y `/api/v2/*`).

### Panel A: PnL y Desempeño por Sesión (`America/Lima`)
- **Por qué hace falta:** Los datos verificados (`NOV 26 – DIC 03`) demuestran asimetría severa por sesión:
  - **Mañana (05–11):** `n=170 | WR 66.5% | Net +$166.10 | PF 1.48` (motor principal).
  - **Tarde (12–17):** `n=33 | WR 39.4% | Net +$4.46 | PF 1.06` (franja 12–14 negativa).
  - **Noche (18–23):** `n=109 | WR 68.8% | Net -$21.99 | PF 0.90 | MaxDD $134.51`.
  - **Madrugada (00–04):** `n=16 | WR 43.8% | Net -$14.28 | PF 0.46`.
- **Endpoint sugerido:** `GET /api/analytics/sessions?mode=demo&days=7`
- **Visualización:** Matriz compacta Sesión × Símbolo (Top 6) + barra horaria `00..23` mostrando NetPnL, WR, PF, Expectancy y horas bloqueadas (`blocked_utc_hours`).

### Panel B: Riesgo Abierto en Tiempo Real (`Open Risk Monitor`)
- **Por qué hace falta:** Hoy `KpiTickerBar` muestra solo el conteo de posiciones (`open / 10`), no cuánto dinero real está en riesgo si todos los SL saltan simultáneamente ni el drawdown diario restante.
- **Métricas clave:**
  - **Riesgo Monetario Abierto ($ y % Equity):** `Σ |entry - SL| * contract_size * volume` (separando posiciones sin protección vs protegidas en breakeven/profit-lock).
  - **Margen Usado / Nivel de Margen MT5 (%)** y **Distancia al Daily Loss Limit / Circuit Breaker**.
  - **Riesgo Real vs Meta Diaria** (referencia de `1R` en USD).
- **Endpoint sugerido:** Ampliar `/api/status` con objeto `risk_summary` (sin crear polling adicional).

### Panel C: Exposición Correlacionada (Clusters de Portafolio)
- **Por qué hace falta:** El Top 6 contiene clusters altamente correlacionados:
  - **Índices US:** `USTECm` + `US500m` + `US30m` (riesgo de triple pérdida sincronizada en shocks macro).
  - **EUR / USD / JPY:** `EURUSDm` + `EURJPYm` + `XAUUSDm` (sensibles a DXY y yields US).
- **Visualización:** Tarjeta de exposición neta por cluster (LONG vs SHORT en lotes y USD en riesgo) con semáforo de alerta cuando ≥2 activos del mismo cluster comparten dirección sin protección en breakeven.
- **Endpoint sugerido:** Incluir `correlated_exposure` dentro de `risk_summary` en `/api/status`.

### Panel D: Estado del Motor RAG y Filtro ML (`AI / ML Health`)
- **Por qué hace falta:** `RAGMemoryEngine` y `entry_quality.joblib` (`minimum_probability=0.35`, `fail_open=true`) influyen en decisiones, pero son **cajas negras** en la UI actual.
- **Métricas clave:**
  - **ML Filter:** Estado (`activo / fail_open / fallback`), versión/fecha de `entry_quality_report.json`, probabilidad del último setup evaluado, tasa de aprobación/veto últimas 24h.
  - **RAG Memory:** Tamaño total de memoria (ej. `734+` trades), cantidad de vecinos recuperados en la última evaluación, similitud promedio y sesgo histórico de casos similares.
  - **SetupCircuitBreaker:** Lista de combinaciones `(símbolo, setup, dirección)` actualmente en cooldown con cuenta regresiva.
- **Endpoint sugerido:** Ampliar `/api/ai_evaluation` + `GET /api/intelligence/health`.

### Panel E: Champion vs Challenger (Activar `ExperimentsTable` existente)
- **Por qué hace falta:** Ya existen `ExperimentsTable.tsx`, `useExperimentLeaderboard.ts` y `/api/experiments`, pero no están conectados en `DashboardPage.tsx`.
- **Acción sin duplicación:** Montar un 5.º tab (`🧪 Experimentos / Champion vs Challenger`) en `DashboardPage.tsx` reutilizando `ExperimentsTable.tsx` y enriqueciendo `/api/experiments` con:
  - Comparativa lado a lado `Champion` (config activa) vs `Challenger` (shadow/paper): `n`, `WR`, `PF`, `Expectancy (R)`, `MaxDD` y semáforo de significancia estadística (`n >= 30`).

### Panel F: Centro de Alertas MT5 e Infraestructura (`MT5 & SRE Alerts`)
- **Por qué hace falta:** El footer solo muestra `mt5Connected: true/false`, ocultando tormentas como los **62 errores `-6 Authorization failed` en 1.8s** o cierres `exchange_desync_closed`.
- **Métricas clave:**
  - Estado de sesión MT5 (`login`, `server`, `Algo Trading`, `trade_mode=DEMO/REAL`), latencia/edad de tick P95.
  - Contador de errores IPC / reconexiones en última hora y última alerta de `exchange_desync_closed` o `UnconfirmedOrderError`.
  - Estado de PostgreSQL (`:5433` vs fallback SQLite), Watchdog heartbeat y modo activo (`demo` / `paper` / `real`) con banner de alta visibilidad si cambiara a `real`.
- **Endpoint sugerido:** `GET /api/health/infra` (reutilizable también por `scripts/bot_watchdog.ps1` y `/health/ready`).

---

## 3. Priorización de Implementación (Sin Romper el Dashboard Actual)

1. **Quick Win (Bajo esfuerzo / Alto valor):** Conectar `ExperimentsTable.tsx` existente como tab en `DashboardPage.tsx`, corregir `/ 10` hardcoded en `KpiTickerBar.tsx` y diferenciar los 6 símbolos activos de los 14 ociosos en `Header.tsx`.
2. **Prioridad Alta (Control de Capital):** Añadir `risk_summary` + `correlated_exposure` en `/api/status` (Paneles B y C) y alertas MT5/IPC (Panel F).
3. **Prioridad Media (Optimización de Edge):** Añadir PnL por sesión `America/Lima` (Panel A) y observabilidad RAG/ML/CircuitBreaker (Panel D).
