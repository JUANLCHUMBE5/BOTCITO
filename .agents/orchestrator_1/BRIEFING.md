# BRIEFING — 2026-09-08T00:10:30Z

## Mission
Orchestrate the development and end-to-end integration of 4 institutional multi-timeframe trading setups (H1/M15/M5), live execution pipeline connectivity, and real-time web visualization with full test coverage and integrity verification.

## 🔒 My Identity
- Archetype: orchestrator
- Roles: orchestrator, user_liaison, human_reporter, successor
- Working directory: c:\Users\leonc\OneDrive\Documentos\Playground\xrp-trading-bot\.agents\orchestrator_1
- Original parent: parent
- Original parent conversation ID: 31dee503-ef5a-4404-9520-927801df6e62

## 🔒 My Workflow
- **Pattern**: Project
- **Scope document**: c:\Users\leonc\OneDrive\Documentos\Playground\xrp-trading-bot\PROJECT.md
1. **Decompose**: Decompose full scope into feature inventory and milestones (Architecture, Setups, Frontend, Integration/E2E).
2. **Dispatch & Execute**:
   - **Direct (iteration loop)**: Dispatch specialists (Explorers -> Workers -> Reviewers/Challengers/Auditors) per milestone.
3. **On failure** (in this order): Retry -> Replace -> Skip -> Redistribute -> Redesign -> Escalate.
4. **Succession**: Self-succeed at 16 spawns, write handoff.md, spawn successor.
- **Work items**:
  1. Survey & Architecture Mapping [pending]
  2. E2E Test Infra & Test Writing Track [pending]
  3. Backend Trading Engine & 4 Setups Implementation [pending]
  4. Web Frontend Real-time Visualization [pending]
  5. Live Bot Connectivity & System Integration [pending]
  6. E2E Verification & Adversarial Hardening [pending]
- **Current phase**: 0 (Survey)
- **Current focus**: Survey & Architecture Mapping

## 🔒 Key Constraints
- NEVER write, modify, or create source code files directly.
- NEVER run build/test commands yourself — require workers to do so.
- NEVER investigate or explore the problem at the code level — dispatch Explorers for technical investigation.
- You MAY use file-editing tools ONLY for metadata/state files (.md) in your .agents/ folder.
- DO NOT CHEAT. All implementations must be genuine.
- Binary veto on integrity violation.
- Never reuse a subagent after it has delivered its handoff — always spawn fresh.

## Current Parent
- Conversation ID: 31dee503-ef5a-4404-9520-927801df6e62
- Updated: 2026-09-08T00:10:03Z

## Key Decisions Made
- Architecture: 4 institutional setups (H1 hammer/long wick + M5 microstructure, H1 50% equilibrium + M5 trigger, Fixed Range Volume Profile + POC, M15 Volume Imbalance body gap) + frontend visualization + trader.py/position_evaluator.py integration.
- Dispatch 3 parallel explorers for initial survey across codebase, backend setups architecture, and frontend architecture.

## Team Roster
| Agent | Type | Work Item | Status | Conv ID |
|-------|------|-----------|--------|---------|
| explorer_survey_1 | teamwork_preview_explorer | Survey Backend Pipeline & Existing Bot Engine | completed | 728598d7-bf8e-4cfe-a2a8-25f5f3c78f93 |
| explorer_survey_2 | teamwork_preview_explorer | Survey Institutional Setups & Strategy Architecture | completed | 0eabfe3e-98f6-4f47-8fdb-70896426d3c0 |
| explorer_survey_3 | teamwork_preview_explorer | Survey Web Frontend & API/WebSocket Visualization | completed | f28f3aae-90d5-48a2-99fb-dbd56b5bdde8 |
| worker_m1_price_action | teamwork_preview_worker | Module 1: Price Action Setups (H1 Hammer + M5 FVG, H1 50% Equilibrium) | completed | abca5328-6d7d-4253-991a-6650348e7abc |
| worker_m2_volume | teamwork_preview_worker | Module 2: Volume & Imbalances (Volume Profile POC, M15 Volume Imbalance) | completed | 5166376b-6820-4650-b0c8-5c5a352fc4c8 |
| worker_m3_pipeline | teamwork_preview_worker | Module 3: Execution Pipeline Integration & Lifecycle Tracker | completed | 7bb46c2a-e7a7-402a-8c22-60e55938d9d7 |
| worker_m4_frontend | teamwork_preview_worker | Module 4: Web Frontend Overlays & Real-time HUD Badges | completed | a60c3eb0-faf8-4e9c-b43a-300eef3d3c02 |
| worker_m5_qa | teamwork_preview_test_writer | Module 5: Direct Production Integration Verification | completed | dc63523c-411a-4af6-9eb0-f228cbf35526 |
| reviewer_1 | teamwork_preview_reviewer | Backend & Trading Logic Review | in-progress | 8832add0-a2f8-4747-95dd-2f7a576e1e0e |
| reviewer_2 | teamwork_preview_reviewer | Frontend & Full System Integration Review | in-progress | 80046e7c-30de-4fe6-9b4c-3ab2544e43d1 |
| challenger_1 | teamwork_preview_challenger | Mathematical Precision & Invariant Challenge | in-progress | caf52175-f47e-4e7d-bb4f-aedaa91d3c58 |
| challenger_2 | teamwork_preview_challenger | FSM State Machine & Invalidation Challenge | in-progress | 06ae5e70-5b67-4b24-87ac-ca6a219b1387 |
| auditor_1 | teamwork_preview_auditor | Forensic Integrity Audit | in-progress | 53fc04cd-2bef-4ff4-86a5-0f966352cac3 |

## Succession Status
- Succession required: no
- Spawn count: 13 / 16 (8 completed, 5 verification agents active)
- Pending subagents: 8832add0-a2f8-4747-95dd-2f7a576e1e0e, 80046e7c-30de-4fe6-9b4c-3ab2544e43d1, caf52175-f47e-4e7d-bb4f-aedaa91d3c58, 06ae5e70-5b67-4b24-87ac-ca6a219b1387, 53fc04cd-2bef-4ff4-86a5-0f966352cac3
- Predecessor: none
- Successor: not yet spawned

## Active Timers
- Heartbeat cron: not started
- Safety timer: none
- On succession: kill all timers before spawning successor
- On context truncation: run `manage_task(Action="list")` — re-create if missing

## Artifact Index
- ORIGINAL_REQUEST.md — Original user request
- PROJECT.md — High-level architecture and milestone roadmap (to be created)
- progress.md — State checkpoint and liveness
