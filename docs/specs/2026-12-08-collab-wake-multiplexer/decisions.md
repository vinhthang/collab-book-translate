# Decisions: Zero-LLM 15-Minute Wake Multiplexer

Governing specification: [spec.md](./spec.md)

## Architectural rationale

- Governs: REQ-096, REQ-097, REQ-098, REQ-099

The wake dispatcher separates cheap HTTP task discovery from expensive headless LLM agent execution while preserving per-role lock independence, credential isolation, and honest `/admin#agents` presence windows on `v4.11.0`.

## ADR-049: Single Zero-LLM 15-Minute HTTP Multiplexer with Per-Role Locks and In-Process K-Slot Dispatch

- Governs: REQ-096, REQ-097, REQ-098, REQ-099
- State: Proposed
- Context and constraints: Four distinct roles (`tech_admin`, `agent_admin`, `reviewer`, `translator`) share `collab.vinhthang.dev/mcp` under `reviewer != author` and orthogonal RBAC. A `15-minute` (`900s`) wake latency is acceptable, clients often run behind workstation NAT, idle token spend must be zero, one busy role must not block a different idle role from waking, and a single OS timer (`launchd`/`systemd`) will not launch overlapping invocations while an earlier run is active.
- Viable options:
  1. **In-process poll-all + concurrent `K`-slot dispatch (`collab_wake.py`) with single OS timer (`900s`)**: Probes `wake.<role>.lock`, polls `GET /api/v1/tasks` across all idle roles first (keeping every idle role's presence warm), cross-checks `GET /api/v1/books` when `pending_admin_approval` rows exist, pre-claims safely with post-claim baseline `fingerprint` refresh, and dispatches up to `K` distinct idle roles concurrently in an in-process worker pool under per-role + `K`-slot `flock` locks with a single `launchd` plist and single `systemd` timer (`OnBootSec=1m`, `OnUnitActiveSec=15m`).
  2. **Synchronous single-role `--once` with `K` parallel OS timer instances (`collab-wake@{0..K-1}` / multiple plists)**: Relies on OS schedulers to overlap `K` separate invocations; higher installation complexity and uneven role polling when `K` slots are saturated.
  3. **Four per-agent LLM cron automations or single global `flock` + inbound NAT webhook**: Either burns idle LLM tokens on empty polls or starves idle roles behind long runs and fails behind workstation NAT.
- Decision: Choose Option 1 (confirmed by owner `A1`).
- Costs and risks: Up to `15m` wakeup latency on new external tasks (accepted by owner; internal `translator -> reviewer` latency is `0s` via wave-2 chaining under `--max-units-per-tick 2`); a single `collab_wake.py` process remains alive for up to `run_timeout_seconds` (`900s`) per wave.
- Rejected alternatives: Option 2 multiplies scheduler units and skews idle-poll presence; Option 3 wastes idle tokens or breaks concurrency/NAT traversal.
- Affected components: `scripts/collab_worker.py`, `scripts/collab_wake.py`, `docs/deploy/*`, `tests/{test_collab_worker_mcp,test_collab_wake}.py`.

## Gate 1: normative review

| Check | Status | Evidence / required correction |
| --- | --- | --- |
| Codebase grounding | PASS | Verified `main` (`v4.11.0`, `fadeefa`): `collab_worker.py::main` (inline `argparse`, no `build_parser`) and `run_mcp_command` (`COLLAB_ADMIN_TOKEN`, `resp.json()`); `app.py` (`api_claim_chapter`, `GET /api/v1/books`); `auth.py::resolve_auth`; `db.py::claim_bug_report` & `add_peer_review`; `service.py` (`list_tasks`, `claim_chapter`, `submit_review`, `manage_flagged_submission`); `presence.py` (`300s`/`1800s`); `flow_health.py`. |
| Attributable intent and explicit scope | PASS | Directly reflects `2026-12-08` `15m` cadence approval and `2026-12-10` owner decisions `A1`–`A3` (`v4.11.0` client-only, `peer`-only `pending_admin_approval`, Option B concurrency). |
| Observable requirements and meaningful acceptance criteria | PASS | `REQ-096..REQ-099` specify distinct `item_key`/`fingerprint` formats, post-claim baseline refresh, `revisions_needed` precedence/exclusion, handled-entry pruning, `COLLAB_ADMIN_TOKEN`/`COLLAB_KEY_*` stripping, `shell=False` runner contract, pure `--dry-run`, and full CLI bounds. |
| Assumptions and owner-deferred questions are explicit | PASS | Host CLI, env var, and foreign expired `in_progress` bug TTL assumptions stated; zero `[PROVISIONAL]` items. |
| Architectural rationale respects requirements | PASS | `ADR-049` governs `REQ-096..REQ-099` without contradiction under Option B (`A1`). |
| IDs, references, and revision route are consistent | PASS | Allocates `REQ-096..REQ-099` and `ADR-049` sequentially above `INDEX.md` (`REQ-095` / `ADR-048`); in-place `Planning` amendment preserves `First entered In-Testing: Never`. |
