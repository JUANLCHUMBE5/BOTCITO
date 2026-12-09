## 2026-09-07T19:18:34-05:00

You are Worker M4: Web Frontend Specialist.
Your working directory is: c:\Users\leonc\OneDrive\Documentos\Playground\xrp-trading-bot\.agents\worker_m4_frontend
Original request path: c:\Users\leonc\OneDrive\Documentos\Playground\xrp-trading-bot\.agents\ORIGINAL_REQUEST.md (and c:\Users\leonc\OneDrive\Documentos\Playground\xrp-trading-bot\ORIGINAL_REQUEST.md). Read it first!
Project document: c:\Users\leonc\OneDrive\Documentos\Playground\xrp-trading-bot\PROJECT.md
Survey specs: c:\Users\leonc\OneDrive\Documentos\Playground\xrp-trading-bot\.agents\explorer_survey_3\survey_report.md

MANDATORY INTEGRITY WARNING:
DO NOT CHEAT. All implementations must be genuine. DO NOT hardcode test results, create dummy/facade implementations, or circumvent the intended task. A teamwork_preview_auditor will independently verify your work. Integrity violations WILL be detected and your work WILL be rejected.

Your exclusive write ownership:
- frontend/src/types/market.types.ts
- frontend/src/components/Chart/CandleChart.tsx
- frontend/src/components/Chart/InstitutionalPanel.tsx (or integrated overlay HUD)

Tasks:
1. In frontend/src/types/market.types.ts:
   - Add TypeScript types for institutional setups: InstitutionalSetup, OverlayZone (FVG, Volume Imbalance), Equilibrium50Line, VolumeProfilePOC, and setup state strings ("Esperando Retesteo", "Gatillo Confirmado", "Idea Muerta/Invalidada").
2. In frontend/src/components/Chart/CandleChart.tsx:
   - Extend the HTML5 Canvas 2D render loop to draw:
     a. Active FVG & Volume Imbalance bands: semi-transparent colored rectangles with dashed boundary lines.
     b. 50% Equilibrium line of H1 institutional candles: distinct dashed line labeled "50% H1 Eq".
     c. Point of Control (POC) line: highlighted dashed line labeled "POC" + relative horizontal volume profile histogram bars on the price scale.
   - Maintain sub-millisecond drawing performance (< 0.5ms per frame) without degrading candle rendering.
3. In frontend/src/components/Chart/InstitutionalPanel.tsx:
   - Create a clean institutional setup HUD/panel showing active setups, direction, timeframe, and color-coded status badges:
     - "Esperando Retesteo" (amber/yellow)
     - "Gatillo Confirmado" (emerald green)
     - "Idea Muerta/Invalidada" (crimson red / strikethrough)
4. Compile the frontend to verify build:
   cd frontend; npm run build
   Ensure it compiles without errors and builds cleanly to ../web.

Maintain progress.md in your working directory and write handoff.md with verification commands and output. Notify parent via send_message when complete.

## 2026-09-08T00:23:32Z
**Context**: CRITICAL USER DIRECTIVE (/boost) RECEIVED.
**Content**: "QUE NO HAGAN PRUEBAS TEST, TODO DE FRENTE AL CÓDIGO".
Implement directly into `frontend/src/` (Canvas 2D overlays on `CandleChart.tsx`, `InstitutionalPanel.tsx`, `market.types.ts`), run `npm run build` to update `../web`, and report completion.
**Action**: Implement and compile production bundle without delay.

## 2026-09-08T00:40:40Z
**Context**: Verification Gate Feedback - Frontend Defensive Access and Props Passing.
**Content**: Please apply the following targeted fixes in the frontend:
1. In `frontend/src/components/Chart/CandleChart.tsx` and `InstitutionalPanel.tsx`: Use defensive fallback/optional chaining when accessing setup properties so that both flat backend schemas (`s.zone_high`, `s.fvg_top`, `s.setup_type`, `s.setup_id`) and nested schemas (`s.levels?.fvg_top`, `s.setup_code`, `s.id`) are seamlessly supported without throwing undefined errors.
2. In `frontend/src/App.tsx`: Pass `setups={market?.snapshot?.institutional_setups}` to `<CandleChart />`.
3. Re-compile the frontend bundle with `npm run build` and verify 0 errors.
**Action**: Apply these fixes, compile, and reply when done.

