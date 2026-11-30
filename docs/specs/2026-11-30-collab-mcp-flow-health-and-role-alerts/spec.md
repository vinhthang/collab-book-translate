# Collab Books MCP Pipeline Flow Visibility & Two-Tier Role-Shortage Alerts (`collab-mcp:v0.12.0` / `MCP v4.11.0`)

- Feature ID: 2026-11-30-collab-mcp-flow-health-and-role-alerts
- Type: enhancement
- Status: In-Testing
- First entered In-Testing: 2026-11-30
- Related specifications: Implements: Changes [2026-11-27-collab-mcp-admin-console-rework](../2026-11-27-collab-mcp-admin-console-rework/spec.md), Changes [2026-11-27-collab-mcp-agent-live-presence-and-readability](../2026-11-27-collab-mcp-agent-live-presence-and-readability/spec.md)

## Problem and source intent

Observed state at `21e103b` (`MCP v4.10.0`):
1. **Opaque pipeline bottlenecks**: `/admin#overview` (`scripts/mcp_server/admin_ui.py`) shows aggregate KPI cards, a flat Action Inbox, and per-book progress rows, without showing the multi-stage translation & governance pipeline (`intake -> parse/seed -> translate -> peer review -> human gates` plus bug engineering and feature triage) or identifying which stage is currently stalled.
2. **Silent role-shortage & self-review deadlocks**: Seven concrete blocking points exist across roles (`agent_admin`, literary `contributor`/`agent_admin`, restricted allowlists, peer-review distinct-agent minimum, `tech_admin`, and Human `/admin`), including the `approval_mode="peer"` self-review ban (`assert_not_self_review` in `scripts/mcp_server/service.py`) where a single online translator deadlocks at `pending_review`, and `restricted` books where global translators exist but `0` are allowlisted. No REST API or UI banner surfaces these role gaps.

Authorizing user intent (`2026-11-30`, prompt + clarified choices `A1`–`A3`):
- **Prompt**: *"one thing is that for me it is very hard to follow the flow, I want to see an alert when there is not enough agent for required role that make the flow running, now there are blocking point, right?"*
- **A1 (Overview Flow Pipeline + Blocker Banner + Dual-Scope JSON API)**: Render an auto-refreshing Flow Pipeline diagram/stepper, role-coverage strip, and Blocker Alert Banner on `/admin#overview`, backed by `GET /admin/api/flow-health` (`ADMIN`-only) and `GET /api/v1/flow-health` (public redacted scope).
- **A2 (Two-Tier Severity)**: Emit `critical` (red) alerts when `0` non-revoked eligible agents exist (or `< 2` distinct eligible agents for `approval_mode="peer"`, or `0` eligible non-author reviewers for `pending_review`), emit `warning` (amber) alerts when eligible agents are registered but `0` are currently active (`connected`, `online`, or `idle` <= 30m) while work is queued, and emit `info` notices for Human `/admin`-only gates.
- **A3 (Branch on Merged `main` / PR #33 + Full Stack + PR)**: Build on merged `v4.10.0` (`agent_admin` open-license intake), deliver linked `docs/specs/` delta, leaf evaluator, DB projection, service, REST routes, `/admin` UI, TDD tests, `v4.11.0` (`v0.12.0`) alignment, and GitHub PR.

## Repository grounding

Inspected at `/home/opc/github/collab-book-translate` (`21e103b`):
- `scripts/mcp_server/presence.py`: `compute_agent_presence` (`connected`, `online <= 300s`, `idle <= 1800s`, `offline`, `never`, `revoked`) and `enrich_and_sort_agents`.
- `scripts/mcp_server/db.py`: `list_books_summary`, `get_book_chapter_counts`, `list_agents_with_stats`, `list_bug_reports`, `list_feature_requests`; `list_submissions` currently fetches full `translation_xml` / `final_txt` blobs instead of a lightweight active-queue summary projection.
- `scripts/mcp_server/service.py`: `assert_not_self_review` (line `3059`), `list_tasks`, `list_agents_with_summary`; no `get_flow_health` method.
- `scripts/mcp_server/app.py`: `/admin`, `/admin/api/agents`, `/api/health`, `/api/v1/feature-catalog`; no `/admin/api/flow-health` or `/api/v1/flow-health` routes.
- `scripts/mcp_server/admin_ui.py`: `_render_admin_html` (lines `1580-2008`) renders Overview KPI grid + Action Inbox without pipeline stages or role-shortage banners.

## Non-goals

- **No outbound webhook delivery**: Webhook alerting is explicitly out of scope per `A1`.
- **No weakening of private-book or security-quarantine boundaries**: `GET /api/v1/flow-health` (public scope) must NEVER expose restricted/private book slugs or titles, `flagged_security` items, or individual agent handles.
- **No circular imports across `scripts/mcp_server/`**: `flow_health.py` stays stdlib-only to preserve the zero-cycle invariant tested by `tests/test_mcp_v480_hardening.py`.

## Requirements

### REQ-093: Pure Leaf Pipeline Flow & Two-Tier Role-Shortage Evaluator

- Source intent: Resolved `A2` (two-tier severity across all pipeline blocking points, peer self-review deadlock, and restricted allowlists).
- Statement: `scripts/mcp_server/flow_health.py` SHALL implement stdlib-only `compute_flow_health` evaluating 8 ordered pipeline stages (Book Pipeline: `intake_open`, `intake_human`, `parse_seed`, `translate`, `peer_review`, `human_approval`; Platform Ops: `bug_engineering`, `feature_triage`) against non-revoked agents grouped by role (`contributor`, `agent_admin`, `tech_admin`; literary pool = `contributor | agent_admin`; active presence = `connection_state in {"connected", "online", "idle"}`). IT SHALL emit: (1) `critical` alerts when queued work has `0` eligible non-revoked agents (including `0` allowlisted agents on `restricted` active books), when an active `approval_mode="peer"` book has `< 2` distinct eligible agents (`peer_mode_understaffed`), or when a `pending_review` submission has `0` eligible non-author registered agents (`peer_review_self_review_deadlock`); (2) `warning` alerts when minimum eligible agents are registered (`>= 1`, or `>= 1` distinct non-author reviewer for `pending_review`) but `0` of them are currently connected/online/idle while work is queued; and (3) `info` alerts when work awaits Human `/admin` gates (`intake_human`, `human_approval`, `flagged_security` bugs, `open`/`under_review` features). `overall_status` SHALL roll up strictly as `"critical"` -> `"warning"` -> `"human_action"` -> `"healthy"`.
- AC-093-1 — Success: Healthy idle workspaces return `overall_status == "healthy"` with `alerts == []` and 8 stages; active open-license intake/parse/translate/peer-review/bug stages trigger exact `critical` alerts when eligible roles (or `< 2` peer agents / `0` non-author reviewers / `0` allowlisted agents) are missing, exact `warning` alerts when registered eligible agents are all `offline`/`never`, and `"ok"` (no alert) once an eligible agent is `connected`, `online`, or `idle`.
- AC-093-2 — Boundary/failure: `revoked` agents are excluded from all capacity counts; `tech_admin` agents never mask missing literary translators or reviewers; when `include_details=False` (`scope="public"`), returned alerts and stages omit individual agent handles and exclude private/restricted books and `flagged_security` records.

### REQ-094: Lightweight Active-Submission Projection, `get_flow_health`, & Dual-Scope REST API

- Source intent: Resolved `A1` (`GET /admin/api/flow-health` + `GET /api/v1/flow-health`).
- Statement: `CollabStore` (`scripts/mcp_server/db.py`) SHALL provide `list_active_submissions_summary()` querying only queued statuses (`pending_review`, `pending_admin_approval`, `remediation_required`, `escalated_to_admin`, `flagged_security`) without loading `translation_xml` or `final_txt` blobs. `CollabMcpService.get_flow_health(ctx, admin_view=False)` (`scripts/mcp_server/service.py`) SHALL combine live agent presence (`enrich_and_sort_agents`), book summaries, chapter counts, active submission summaries, and open/in-progress bug & feature queues, restricting `admin_view=False` strictly to `public_corpus=True` + `access_mode="public"` books (excluding `flagged_security` items and handles). `app.py` SHALL expose `GET /admin/api/flow-health` & `GET /api/v1/admin/flow-health` (`assert_admin` -> `403` for non-`ADMIN`) and `GET /api/v1/flow-health` (`scope="public"`).
- AC-094-1 — Success: `GET /admin/api/flow-health` returns `200` for `ADMIN` with full 8-stage flow health, role summary, private/restricted book alerts, and live updates after agent presence or role changes; `GET /api/v1/flow-health` returns `200` for anonymous/`AGENT_KEY` callers with public-book blockers and role totals.
- AC-094-2 — Boundary/failure: Non-`ADMIN` callers (`ANONYMOUS`, `contributor`, `agent_admin`, `tech_admin`) receive `403` on `/admin/api/flow-health` and `/api/v1/admin/flow-health`; `GET /api/v1/flow-health` never leaks restricted/private book titles or slugs, `flagged_security` queues, or agent handles; `list_active_submissions_summary()` omits `translation_xml` and `final_txt`.

### REQ-095: `/admin#overview` Flow Pipeline, Role-Coverage Strip, Auto-Refresh Banner, & `v4.11.0`

- Changes: [2026-11-27-collab-mcp-admin-console-rework/REQ-075](../2026-11-27-collab-mcp-admin-console-rework/spec.md#req-075-modular-admin-workspace-console-ui-unified-chrome-adminthreads-adminread--v450), [2026-11-27-collab-mcp-agent-live-presence-and-readability/REQ-081](../2026-11-27-collab-mcp-agent-live-presence-and-readability/spec.md#req-081-readable-adminagents-ui-live-10s-auto-refresh-overview-online-kpi--v470)
- Source intent: Resolved `A1` & `A3` (Overview visual flow pipeline + auto-refreshing role blocker alert banner + `v4.11.0` release parity).
- Previous contract: `/admin#overview` rendered KPI cards, Action Inbox, and Books Progress without a pipeline flow visualizer, role coverage breakdown, role-shortage alert banner, or Overview live polling; server/plugin reported `"4.10.0"` (`v0.11.0`).
- Statement: `scripts/mcp_server/admin_ui.py` SHALL render at the top of `#tab-overview` an SSR + live-updatable `#flow-alerts-container` (showing `critical` / `warning` / `info` / `healthy` banners naming missing roles, required vs online/registered counts, and affected books) and `#flow-pipeline-container` (role coverage pills for `agent_admin`, `contributor`, `tech_admin`, and `Human Admin` plus clickable 8-stage pipeline stepper cards with `data-tab` navigation), accompanied by `#btn-refresh-flow`, `#chk-overview-autorefresh` (10s polling when Overview is visible), and `#flow-health-stamp`, triggering `refreshFlowHealth()` on role change, key mint, and revoke/reactivate via delegated click handling and HTML-escaping all dynamic strings. Server (`/api/health`, `/llms.txt`, `MCPServer`, `MCP_SERVER_INSTRUCTIONS`), `admin_ui.py` (`v4.11.0`), `plugin.json`, `README.md`, and `.github/workflows/ci-cd.yml` (`v0.12.0`) SHALL advance cleanly and pass `node --check`.
- AC-095-1 — Success: `/admin` renders `#flow-alerts-container`, `#flow-pipeline-container`, `#chk-overview-autorefresh`, `#btn-refresh-flow`, and `v4.11.0`; `/api/health`, `/llms.txt`, `plugin.json`, and MCP `initialize` report `"4.11.0"`; `.github/workflows/ci-cd.yml` targets `v0.12.0`; extracted `_ADMIN_JS` passes `node --check`.
- AC-095-2 — Boundary/failure: `<script>` payloads inside blocked book titles/slugs are HTML-escaped cleanly in rendered flow alert banners; full `pytest` suite (including zero-circular-import AST checks and `TOOL_TO_FEATURE_AREA` parity) passes with `0` failed and `0` skipped tests.

## Assumptions and owner-deferred questions

- Horizontal multi-replica scaling is not active in production (`collab.vinhthang.dev` runs a single `collab-mcp` instance), so `AgentPresenceTracker` plus DB `last_seen_at` provides authoritative live vs idle vs offline state (`A2`).
- Existing version-check assertions across `tests/test_mcp_*.py`, `tests/test_collab_config.py`, and `tests/test_collab_worker_mcp.py` check the active hub version (`4.10.0` / `v0.11.0`) and will be updated to `4.11.0` / `v0.12.0`. No `[PROVISIONAL]` items remain.

## Approvals and lifecycle history

- `2026-11-30`: `Draft -> Approved` — User approved `A1`–`A3` authorizing the 8-stage Pipeline Flow Visualizer, two-tier Critical/Warning Role-Shortage Alerts, `/admin/api/flow-health` + `/api/v1/flow-health` endpoints, and `v4.11.0` (`v0.12.0`) delivery on `main`.
- `2026-11-30`: `In-Progress -> In-Testing` — Completed Stages 1–3 (`401 passed in 34.56s`, `node --check` exit `0`, `mutation-guard` `20/20` (`100.0%`) on `flow_health.py` + `4/4` (`100.0%`) targeted hunks on `db.py`/`service.py`, single-agent `code-review` `0` P0/P1). See [Run 1](./verification.md#run-1--2026-11-30).
