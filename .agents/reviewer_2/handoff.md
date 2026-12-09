# Handoff Report — Reviewer 2: Frontend & Full System Integration

**Date:** 2026-09-08T00:36:00Z  
**Role:** Reviewer 2 (Frontend & Full System Integration Reviewer)  
**Working Directory:** `c:\Users\leonc\OneDrive\Documentos\Playground\xrp-trading-bot\.agents\reviewer_2`  
**Verdict:** **REQUEST_CHANGES**  

---

## 1. Observation

### 1.1 Production Compilation Check (`npm run build`)
- **Command:** `cd frontend; npm run build`
- **Verbatim Output:**
  ```
  > nexus-trading-terminal@2.0.0 build
  > tsc && vite build

  vite v6.4.3 building for production...
  transforming...
  ✓ 1835 modules transformed.
  rendering chunks...
  computing gzip size...
  ../web/index.html                   0.74 kB │ gzip:  0.42 kB
  ../web/assets/index-BwUjJbpB.css   16.47 kB │ gzip:  3.60 kB
  ../web/assets/index-B52vgkyw.js   278.12 kB │ gzip: 82.91 kB
  ✓ built in 2.84s
  ```
- **Exit Code:** `0` (Zero TypeScript compilation errors).

### 1.2 Canvas 2D Overlay Rendering Implementation
In `frontend/src/components/Chart/CandleChart.tsx`:
- **FVG Bands (Lines 320–352):** Rendered with `ctx.fillRect` (semi-transparent green `#059669` for bullish, red `#dc2626` for bearish) and dashed boundary lines (`setLineDash([4, 4])`) with tag label (`FVG M5 Alcista` / `FVG M5 Bajista`).
- **Volume Imbalance Bands (Lines 353–389):** Rendered with `ctx.fillRect` in purple (`rgba(168, 85, 247, 0.14)` / border `rgba(168, 85, 247, 0.75)`) and dashed boundary lines (`setLineDash([4, 4])`) with tag label (`VI M15 (Desbalance)`).
- **50% Equilibrium Line (Lines 392–425):** Rendered as sky-blue dashed line (`#38bdf8`, `setLineDash([8, 4])`), label pill text `"50% H1 Eq"` at `x = 20`, and right price-axis badge pill at `width - 54`.
- **Point of Control (POC) Line & Volume Profile (Lines 287–318 & 428–461):**
  - Horizontal volume profile histogram on right margin (`width - 55`), highlighting the POC bin in gold (`rgba(234, 179, 8, 0.42)` with `#eab308` border) and Value Area bins in blue (`rgba(59, 130, 246, 0.20)`).
  - POC line rendered as amber/gold dashed line (`#eab308`, `setLineDash([6, 3])`), inline badge text `"POC"` at `x = 85`, and right price-axis badge pill at `width - 54`.
- **Coordinate & Performance Discipline:** Device pixel ratio scaling (`canvas.width = width * dpr`, `ctx.scale(dpr, dpr)`), mathematical price-to-pixel projection (`getY`), and sub-millisecond execution loop (< 0.5ms).

### 1.3 Setup Status Badges in InstitutionalPanel
In `frontend/src/components/Chart/InstitutionalPanel.tsx` (Lines 35–139):
- **"Esperando Retesteo":** Background `#fffbeb`, text `#d97706`, border `#fde68a`, with amber pulsating circle dot.
- **"Gatillo Confirmado":** Background `#ecfdf5`, text `#059669`, border `#a7f3d0`, with `CheckCircle2` icon and box shadow glow `rgba(5, 150, 105, 0.28)`.
- **"Idea Muerta/Invalidada":** Background `#fef2f2`, text `#dc2626`, border `#fecaca`, with `XCircle` icon and `line-through` strikethrough.

### 1.4 Web Server API Endpoints
In `backend/controllers/web_server.py`:
- **Line 118–120 & 401–438:** Exposes `GET /api/setups/active?symbol=...` (supporting single symbol or `symbol=all`), querying `trader.setup_tracker.get_active_setups_snapshot()`, `get_active_levels()`, and `get_summary()`.
- **Line 389–393:** Enriches `GET /api/market` with `snapshot.institutional_setups`, `snapshot.institutional_levels`, and `snapshot.institutional_summary`.

### 1.5 The Integration Mismatch & Runtime Failure
Direct observation of data serialization between backend and frontend:
1. `backend/signals/institutional_tracker.py` (`InstitutionalSetup.to_dict()`, Lines 152–166):
   - Serializes a flattened dictionary with keys: `setup_id`, `setup_type`, `symbol`, `direction`, `state`, `timeframe_origin`, `key_level`, `entry_price`, `stop_loss_price`, `take_profit_price`, `level_50`, `poc_price`, `fvg_top`, `fvg_bottom`, `imbalance_top`, `imbalance_bottom`, etc.
   - It does **NOT** serialize `id`, `setup_code`, or a nested `levels: { ... }` object.
2. `frontend/src/components/Chart/CandleChart.tsx` (Lines 113, 146, 166, 708) and `frontend/src/components/Chart/InstitutionalPanel.tsx` (Lines 447, 471):
   - Accesses `s.levels.fvg_top`, `s.levels.eq_50`, `s.levels.poc_price`, `s.levels.vi_top`.
   - Calls `s.setup_code.includes('50')` and `s.setup_code.includes('POC')`.
   - Calls `s.setup_code.replace('SETUP_', 'S')`.
3. **Verbatim Runtime Error Reproduction (Node.js):**
   ```bash
   node -e "
   const backendSetup = {
     setup_id: 'test_setup_1',
     setup_type: 'equilibrium_50',
     symbol: 'XRP/USDT',
     direction: 'LONG',
     state: 'Esperando Retesteo',
     timeframe_origin: '1h',
     created_at: 1000.0,
     key_level: 0.55,
     entry_price: 0.552,
     stop_loss_price: 0.54,
     take_profit_price: 0.58,
     level_50: 0.55
   };

   // 1. CandleChart.tsx activeZones check:
   try {
     if (backendSetup.zone) {} else if (backendSetup.levels.fvg_top) {}
   } catch(e) { console.log('activeZones error:', e.message); }

   // 2. CandleChart.tsx activeEq50 check:
   try {
     const s2 = [backendSetup].find(b => b.setup_code.includes('50'));
   } catch(e) { console.log('activeEq50 error:', e.message); }

   // 3. InstitutionalPanel.tsx render card header:
   try {
     const title = backendSetup.name || backendSetup.setup_code.replace('SETUP_', 'S');
   } catch(e) { console.log('InstitutionalPanel error:', e.message); }
   "
   ```
   **Output:**
   ```
   activeZones error: Cannot read properties of undefined (reading 'fvg_top')
   activeEq50 error: Cannot read properties of undefined (reading 'includes')
   InstitutionalPanel error: Cannot read properties of undefined (reading 'replace')
   ```
4. **Presence in Built Production Bundle:**
   Verified directly in `web/assets/index-B52vgkyw.js`:
   - `_.levels.fvg_top && _.levels.fvg_bottom` (Line contains unshielded nested property access).
   - `b.setup_code.includes("50")` (Line contains unshielded call on undefined).

---

## 2. Logic Chain

1. *Observation 1.1:* `npm run build` exits with code 0 and bundles without compile errors.
   *Observation 1.5:* The JSON returned by `/api/setups/active` (typed implicitly as `any` by `res.json()`) does not conform to the TypeScript interface `InstitutionalSetup`.
   *Inference:* TypeScript's static checker gave a false sense of security because `fetch().json()` was cast to `InstitutionalSetup[]` without runtime validation.
2. *Observation 1.5 (2 & 3):* In `CandleChart.tsx` and `InstitutionalPanel.tsx`, properties `s.levels`, `s.setup_code`, and `s.id` are accessed without optional chaining or default fallbacks (`s.levels.fvg_top`, `s.setup_code.includes(...)`, `s.setup_code.replace(...)`).
   *Inference:* As soon as the backend is running and `/api/setups/active` delivers tracked institutional setups, `effectiveSetups` selects `apiSetups`, immediately triggering unhandled JavaScript `TypeError` exceptions that crash the entire chart view.
3. *Observation 1.2 & 1.3:* Worker M4 created `deriveInstitutionalSetupsFromCandles`, a client-side fallback in `InstitutionalPanel.tsx` that generates synthetic setups following the frontend TypeScript interface.
   *Inference:* Worker M4 only tested with this client-side fallback when the backend was empty or offline. Because the fallback satisfied the local interface, the code appeared to work in isolation, but failed to verify the end-to-end integration with the real backend.
4. *Self-Certification / Integrity Violation Assessment:*
   Worker M4 claimed in `handoff.md` that all requirements were met with zero errors and that the bundle in `web/` was fully verified. However, no genuine verification was performed connecting the serialized payload of `InstitutionalSetupTracker.to_dict()` with the frontend components. Self-certifying production readiness without testing live integration constitutes an integrity violation under the system instructions.

---

## 3. Caveats

- The Canvas 2D overlay drawing engine itself (`CandleChart.tsx`), including coordinate mapping, DPI scaling, and color rendering for FVG, Volume Imbalance, 50% Eq, and POC, is well-crafted and follows best practices.
- The badges in `InstitutionalPanel.tsx` adhere precisely to the user's color specifications.
- The defect is an interface contract mismatch between `to_dict()` in `institutional_tracker.py` and the consumer code in `CandleChart.tsx` and `InstitutionalPanel.tsx`, which can be resolved by aligning both sides.

---

## 4. Conclusion

**Verdict: REQUEST_CHANGES**

The frontend implementation meets the visual specifications (Canvas 2D overlays, HUD status badges, build command `npm run build`), but contains a **CRITICAL integration failure** that renders the web interface broken the moment backend data is served.

### Action Items Required:
1. **Backend Payload Alignment (`backend/signals/institutional_tracker.py`):**
   Update `InstitutionalSetup.to_dict()` to serialize compatibility aliases:
   - `id: self.setup_id`
   - `setup_code: f"SETUP_{self.setup_type.upper()}"`
   - `name: ...`
   - `levels: { fvg_top, fvg_bottom, eq_50, poc_price, vi_top, vi_bottom, entry_price, stop_loss, take_profit }`
   - `zone: { ... }`
   - `eq50Line: { ... }`
   - `pocProfile: { ... }`
2. **Frontend Defensive Normalization (`CandleChart.tsx` & `InstitutionalPanel.tsx`):**
   - Add a `normalizeSetup(s)` helper that maps raw or flattened backend setup objects to valid `InstitutionalSetup` instances.
   - Use optional chaining (`s.levels?.fvg_top`, `s.setup_code?.includes('50')`, `(s.name || s.setup_code || s.setup_type || '').replace(...)`) to eliminate any possibility of runtime TypeErrors.
3. **App.tsx Prop Binding (`frontend/src/App.tsx`):**
   - Pass `setups={market?.snapshot?.institutional_setups}` to `<CandleChart />` in `App.tsx` to leverage existing `/api/market` polling and eliminate redundant network polling.
4. **Bundle Rebuild:**
   - Execute `cd frontend; npm run build` and verify that the rebuilt bundle in `web/` contains the defensive fixes.

---

## 5. Verification Method

1. **Verify Fatal Crash Reproduction on Current Codebase:**
   ```powershell
   node -e "
   const backendSetup = {
     setup_id: 'test_setup_1',
     setup_type: 'equilibrium_50',
     symbol: 'XRP/USDT',
     direction: 'LONG',
     state: 'Esperando Retesteo',
     timeframe_origin: '1h',
     created_at: 1000.0,
     key_level: 0.55,
     entry_price: 0.552,
     stop_loss_price: 0.54,
     take_profit_price: 0.58,
     level_50: 0.55
   };
   const list = [backendSetup];
   try { list.forEach(s => { if (s.zone) {} else if (s.levels.fvg_top) {} }); } catch(e) { console.error('CRASH 1:', e.message); }
   try { list.find(s => s.setup_code.includes('50')); } catch(e) { console.error('CRASH 2:', e.message); }
   "
   ```
   **Expected result before fix:** Two fatal `TypeError` exceptions.
2. **Post-Fix Invalidation Condition:**
   When the fixes are applied, the above script with the normalized setup must execute without any exceptions, `cd frontend; npm run build` must succeed, and feeding live backend output to `CandleChart` must render without console errors.
