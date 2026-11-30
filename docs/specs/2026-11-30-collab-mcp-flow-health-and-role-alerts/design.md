# Design: Pipeline Flow Visibility & Two-Tier Role-Shortage Alerts (`v4.11.0`)

Sources: [spec.md](./spec.md), [decisions.md](./decisions.md)

## Components

| Requirement / AC | Path and symbol | Responsibility / change |
| --- | --- | --- |
| REQ-093 / AC-093-1, AC-093-2 | `scripts/mcp_server/flow_health.py` (`compute_flow_health`) | Pure stdlib evaluator computing 8 pipeline stages (`intake_open`, `intake_human`, `parse_seed`, `translate`, `peer_review`, `human_approval`, `bug_engineering`, `feature_triage`), per-role registered/active counts, two-tier `critical`/`warning`/`info` alerts, self-review deadlock detection, and `scope="public"` redaction. |
| REQ-094 / AC-094-1, AC-094-2 | `scripts/mcp_server/db.py` (`CollabStore.list_active_submissions_summary`) | Lightweight SQL projection selecting `id, book_slug, chapter_id, author_actor_id, author_handle, status, round_number, max_rounds, created_at, updated_at` only for active queued submission statuses without `translation_xml`/`final_txt` blobs. |
| REQ-094 / AC-094-1, AC-094-2 | `scripts/mcp_server/service.py` (`CollabMcpService.get_flow_health`) | Enrich agents with `self.presence`, aggregate books/chapters/active submissions/bugs/features, enforce `assert_admin` for `admin_view=True`, filter strictly to `public_corpus & access_mode="public"` (no `flagged_security`, no handles) for `admin_view=False`, and delegate to `compute_flow_health`. |
| REQ-094, REQ-095 / AC-094-1, AC-094-2, AC-095-1 | `scripts/mcp_server/app.py` | Expose `GET /admin/api/flow-health`, `GET /api/v1/admin/flow-health`, and `GET /api/v1/flow-health`; pass `flow_health` into `_render_admin_html` on `GET /admin`; advance `/api/health`, `/llms.txt`, `MCPServer`, and `MCP_SERVER_INSTRUCTIONS` to `"4.11.0"`. |
| REQ-095 / AC-095-1, AC-095-2 | `scripts/mcp_server/admin_ui.py` | Add Flow Alert Banner (`#flow-alerts-container`) + 8-stage Pipeline Stepper & Role Coverage Strip (`#flow-pipeline-container`) to `#tab-overview`, delegated `[data-tab]` switching, `#chk-overview-autorefresh` 10s polling (`refreshFlowHealth()`), HTML escaping (`_esc` / `escHtml`), and `v4.11.0` badge. |
| REQ-095 / AC-095-1 | `plugin.json`, `README.md`, `.github/workflows/ci-cd.yml` | Advance version strings to `"4.11.0"` (`"v0.12.0"`) and document flow-health monitoring endpoints and alerts. |

## Interfaces and flow

- **Role Pools & Active Presence (`flow_health.py`)**:
  - `registered`: `not bool(str(agent.get("revoked_at") or "").strip())`.
  - `warm` (counted as non-offline active capacity per `A2`): `connection_state in {"connected", "online", "idle"}` (active `<= 30m`). Also track `online` (`connected` / `online` `<= 5m`) in `roles` summary.
  - Literary pool: `role in {"contributor", "agent_admin"}`; Coordinator pool: `role == "agent_admin"`; Engineering pool: `role == "tech_admin"`; Bug Handler pool: `role in {"tech_admin", "agent_admin"}`.
- **Two-Tier Evaluation per Stage**:
  1. `intake_open`: clean `pending_approval` books (`license_id in PUBLIC_CORPUS_LICENSES`, `access_mode == "public"`). Needs `>= 1` `agent_admin` (`role_missing_agent_admin` critical / `role_offline_agent_admin` warning).
  2. `intake_human`: `owner-permission`/`restricted` `pending_approval` or `flagged_security` books -> `info` (`human_admin_intake`).
  3. `parse_seed`: `approved_pending_parse`, `seeding`, `seed_failed` books. Needs `>= 1` `agent_admin` (`role_missing_agent_admin_parse` critical / `role_offline_agent_admin_parse` warning).
  4. `translate`: `active` books with `open_chapters > 0` or `remediation_required` submissions:
     - `public` books: need `>= 1` literary agent (`role_missing_translator` critical / `role_offline_translator` warning).
     - `restricted` books: need `>= 1` non-revoked literary agent in `allowed_agents` (`restricted_book_no_allowlisted_agents` critical / `restricted_book_allowlisted_offline` warning).
     - `approval_mode == "peer"` active books with `open_chapters > 0`: also check total eligible distinct literary pool `>= 2` (`peer_mode_understaffed` critical).
  5. `peer_review`: `pending_review` submissions. For each queued submission, compute eligible literary agents matching `author_actor_id != sub.author_actor_id` (and `author_handle != sub.author_handle` when actor/handle differs, intersected with `allowed_agents` if book is `restricted`):
     - If `0` registered eligible non-author reviewers exist -> `critical` (`peer_review_self_review_deadlock`).
     - Else if `0` warm non-author reviewers are online/idle -> `warning` (`peer_review_reviewers_offline`).
  6. `human_approval`: `pending_admin_approval`, `escalated_to_admin`, `flagged_security` submissions -> `info` (`human_admin_submissions`).
  7. `bug_engineering`: `accepted`/`in_progress` bugs need `>= 1` `tech_admin` (`role_missing_tech_admin` critical / `role_offline_tech_admin` warning); `open` bugs need `>= 1` bug handler (`role_missing_bug_handler` critical / `role_offline_bug_handler` warning); `flagged_security` bugs -> `info` (`human_admin_flagged_bugs`).
  8. `feature_triage`: `open`/`under_review` feature requests -> `info` (`human_admin_features`).

## Boundaries and recovery

- `GET /admin/api/flow-health` and `GET /api/v1/admin/flow-health` strictly enforce `assert_admin(ctx)` (`403`).
- `GET /api/v1/flow-health` sets `scope="public"`, `include_details=False`, pre-filters non-public/restricted books and `flagged_security` records, and strips handles (`details=[]` on affected books beyond public slugs/titles).
- If DB summary calls encounter missing optional fields (e.g., partial unit-test inputs), `flow_health.py` normalizes types cleanly without failing closed or throwing `KeyError`.

## Dependencies and unresolved design work

None.
