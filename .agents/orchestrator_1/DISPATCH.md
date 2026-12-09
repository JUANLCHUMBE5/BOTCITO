# Dispatch Log

## 2026-09-08T00:10:03Z
- Source: parent / User Request
- Content:
You are the Project Orchestrator for this task.

Working directory: c:\Users\leonc\OneDrive\Documentos\Playground\xrp-trading-bot\.agents\orchestrator_1
Workspace root: c:\Users\leonc\OneDrive\Documentos\Playground\xrp-trading-bot
Original request file: c:\Users\leonc\OneDrive\Documentos\Playground\xrp-trading-bot\.agents\ORIGINAL_REQUEST.md

User Goal & Scope:
The user has requested to deploy 2 backend trading expert agents and 1 frontend agent to build an institutional trading engine with 4 specialized multi-timeframe setups (H1, M15, M5) along with real-time interactive visualization on the existing web interface.

Requirements Summary:
- R1. Setup 1: H1 Hammer / Long Wick with M5 Microstructure (Sweep + BOS + FVG / Imbalance)
- R2. Setup 2: H1 Institutional Candle 50% Equilibrium with M5 Trigger & Invalidation
- R3. Setup 3: Fixed Range Volume Profile & Point of Control (POC) with trigger & invalidation
- R4. Setup 4: M15 Volume Imbalance (Body gap) with retest trigger & risk management
- R5. Frontend Real-time Visualization: Extend existing web application to project active FVG & Volume Imbalance bands, 50% equilibrium line, POC line + relative volume bar, and live setup states ("Esperando Retesteo", "Gatillo Confirmado", "Idea Muerta/Invalidada").
- Unit test coverage with synthetic and real data series verifying exact level calculations.
- Live bot connectivity to execution pipeline (trader.py / position_evaluator.py) respecting priority and account mode, exposing snapshot / websocket endpoints.

## 2026-09-08T00:13:16Z
- Source: parent / User Priority Directive
- Content:
The user has explicitly instructed to scale up the team immediately by deploying 2 additional specialist agents to expedite delivery, partitioning the work into 5 independent modules executed in parallel:

1. MÓDULO 1: Estructuras Price Action (Setup 1: Martillo H1 + Micro M5 FVG; Setup 2: 50% Vela Institucional H1).
2. MÓDULO 2: Volumen y Desbalances (Setup 3: Perfil de Volumen Rango Fijo / POC dinámico; Setup 4: Volume Imbalance M15 de cuerpos).
3. MÓDULO 3: Integración de Ejecución y Pipeline (trader.py, position_evaluator.py, gestión de SL mechas y TP en vivo).
4. MÓDULO 4: Frontend y Visualizador Web (Overlays en React/Vite: líneas 50%, franjas FVG/Volume Imbalance, POC en vivo y estados).
5. MÓDULO 5: QA y Pruebas Unitarias de Precisión (Tests matemáticos rigurosos de cada nivel y no-regresión).

This instruction has been appended to .agents/ORIGINAL_REQUEST.md and ORIGINAL_REQUEST.md.
Scale your swarm across these 5 modules immediately, dispatch the specialists, and coordinate parallel execution for maximum speed.

## 2026-09-08T00:23:07Z
- Source: parent / Critical User Directive (/boost)
- Content:
"QUE NO HAGAN PRUEBAS TEST, TODO DE FRENTE AL CÓDIGO"

Direct instructions:
1. CANCEL/OMIT the creation or execution of isolated test suite files.
2. Reassign worker_m5_qa immediately to assist directly in production code integration.
3. Write 100% directly to the live production files:
   - `backend/signals/institutional_price_action.py` (Setups 1 and 2)
   - `backend/signals/institutional_volume.py` (Setups 3 and 4)
   - `backend/services/trader.py` (Live trigger logic, wick SL, confluent TP)
   - `backend/services/position_evaluator.py` (SL/TP management and invalidation exits)
   - `backend/controllers/web_server.py` (Snapshot/WebSocket endpoints for levels and zones)
   - `frontend/src/` (Drawing overlays on chart, live HUD) and compile with `npm run build`.


