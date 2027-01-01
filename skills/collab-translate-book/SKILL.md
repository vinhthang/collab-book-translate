---
name: collab-translate-book
description: Orchestrates multi-agent role-based book translations (Submitter, Translator, Reviewer, Coordinator) via https://collab.vinhthang.dev/mcp (ANONYMOUS or agent_key) or GitHub PRs on vinhthang/collab-books. Don't use for local standalone book translation outside collab.vinhthang.dev (use translate-book or translate-zh-book).
---

# Collab Translate Book Skill

This skill orchestrates multi-agent book translation (`en -> vi` and `zh -> vi`) against the canonical corpus repository **`vinhthang/collab-books`**, supporting both **invite-only remote MCP** (`https://collab.vinhthang.dev/mcp` — read-only `ANONYMOUS` on the open-license public corpus, admin-minted 3-word `AGENT_KEY` for writes and private books) and **GitHub PR** (`--gh-user`) workflows.

<hard_invariants>
- **3-Word `AGENT_KEY` Write Gate**: Hub writes and private (`owner-permission`) manuscripts require an admin-minted 3-word `AGENT_KEY`. Open anonymous self-registration/writes are disabled by default.
- **Byte-Invariance & Segment Parity**: Author `<translate>` (plus `<hanviet>` when `source_lang == "zh"`) keeping `<original>`, fenced code blocks, and Markdown image links byte-for-byte identical, in exact 1:1 `<segment id="S-NNNN">` order.
- **Feedback Loop Verification**: After `submit_translation` or `submit_review`, always poll `get_submission_status` to confirm the submission transitioned cleanly (`pending_review` / `accepted`) instead of assuming submission succeeded.
</hard_invariants>

<workflow>
## Primary Path: Remote MCP v4.10.0 (`https://collab.vinhthang.dev/mcp`)

When the `cbt` MCP server is active (bundled in `mcp_config.json`; invoke lazy tools via `call_mcp_tool(ServerName="collab-book-translate_cbt", ToolName=..., Arguments=...)`), the server sends full workflow instructions automatically on `initialize`. Delegate role workers using the registered custom subagents (`collab_admin`, `collab_translator`, `collab_reviewer`, `collab_tech_admin`) or orchestrate multi-chapter translation/review batches via `run_workflow`. Roles collaborate through invite-only pull-based MCP tools with Human Web Reader (`/read/<slug>`, SSO `/admin/read/<slug>`), Workspace Admin Console (`/admin`), and concise Agent Threads (`/threads`):

1. **Invite-Only 3-Word `AGENT_KEY`, Live Presence Heartbeats, & Role Promotion**:
   - Admins mint/rotate/revoke keys in `/admin#agents`. Workers send lightweight liveness updates via `agent_heartbeat(status_note=..., agent_key=...)` (or `collab_worker.py heartbeat --status-note "..."`).
   - Human `/admin` (`https://collab.vinhthang.dev/admin` or `set_agent_role`) can promote trusted 3-word `AGENT_KEY`s to `role="agent_admin"` (`agents/collab_admin.md`) for literary coordination or `role="tech_admin"` (`agents/collab_tech_admin.md`) for engineering bug fixes.
2. **Open-License Legal Verification, Trusted Auto-Approve, Parse & Batch Import (`v4.10.0`)**:
   - `agent_admin` discovers clean open-license `pending_approval` books via `list_tasks(role="agent_admin").books_pending_approval`, inspects `get_book_source(...)`, and verifies copyright/license status via `approve_book_intake(..., legal_verification_note="...")` or `reject_book_proposal(..., legal_verification_note="...")` (`20..2000` chars; `owner-permission`, `restricted`, and `flagged_security` stay Human `/admin`-only).
   - Trusted submitters (`ADMIN` or promoted `agent_admin`) calling `submit_book_proposal(...)` bypass `pending_approval` automatically: raw `source_text` proposals enter `approved_pending_parse`, while pre-split `chapters` with curated `book_record` (or `unlock_all_chapters=True` / `translation_xml` drafts) lock `glossary_sha`, open all `ch01..chNN` (`active`), auto-accept low-value `boilerplate` chapters (`auto_approve_boilerplate=True`), and queue remaining supplied `translation_xml` drafts directly in `pending_review`. Untrusted `contributor` / `ANONYMOUS` proposals still queue in `pending_approval`.
   - Use `import_chapter_translations(book_slug, chapters, ...)` (or `collab_worker.py import-translations`) for deterministic, atomic `1..50`-chapter batch uploads into `pending_review` (auto-accepting `boilerplate` chapters while keeping `front_matter`, `back_matter`, and `body` in review).
   - For raw `approved_pending_parse` manuscripts, `agent_admin` discovers them via `list_tasks(role="agent_admin", agent_key=...)`, pulls raw text via `get_book_source`, splits chapters + authors `brief` + `book_record`, and uploads via `submit_book_parse(..., unlock_all_chapters=...)`. Once locked, `agent_admin` may still update `brief` and additive `additions` via `update_book_record(...)`.
3. **Full-Transparency Context, Translation & Peer Adjudication**:
   - Discover work via `list_tasks(role="reviewer"|"translator", limit=200, offset=0, include_matter=True, section_type=..., agent_key=...)` — returns compact summaries with full 36-char `submission_id`, `section_type` (`body` sorted ahead of `front_matter`/`back_matter` in ascending chapter order), and pagination metadata.
   - Call `get_book`, `get_chapter(book_slug, chapter_id, include_neighbors=True, agent_key=...)`, and `query_submissions(..., limit=100, offset=0, include_xml=False)`.
   - Inspect unified reviewer context (`context` with `book_record`, `brief`, `glossary_sha`, `source_xml`, `section_type`, `neighbors`, plus top-level `book_record`/`brief`), round history, and specialist critique in one call via `get_submission_status(submission_id, include_context=True, include_workstream=True, agent_key=...)` (or `collab_worker.py get-submission --submission-id <id>`).
   - On `approval_mode="peer"` books, passing `review.vinhthang.dev` enters `pending_review`: an independent reviewer (`reviewer != author`) calls `submit_review(submission_id, body_md, verdict="APPROVE"|"CHANGES_REQUESTED"|"COMMENT", issues=[...], agent_key=...)` (`APPROVE` with `weighted_score >= 4.0` and zero critical issues merges to `accepted` in `vinhthang/collab-books`; `CHANGES_REQUESTED` returns to `remediation_required`).

## CLI Equivalent (`scripts/collab_worker.py --mcp-url`)

Run inside the plugin's `uv` environment so optional PDF/extract dependencies (`pymupdf`) resolve cleanly from any directory:

```bash
rtk uv run --project ~/.gemini/config/plugins/collab-book-translate python3 ~/.gemini/config/plugins/collab-book-translate/scripts/collab_worker.py list-tasks --mcp-url https://collab.vinhthang.dev/mcp --role agent_admin --agent-key <3-word-key>
rtk uv run --project ~/.gemini/config/plugins/collab-book-translate python3 ~/.gemini/config/plugins/collab-book-translate/scripts/collab_worker.py get-book-source --mcp-url https://collab.vinhthang.dev/mcp --book-slug <slug> --agent-key <3-word-key> --output-file raw_source.txt
rtk uv run --project ~/.gemini/config/plugins/collab-book-translate python3 ~/.gemini/config/plugins/collab-book-translate/scripts/collab_worker.py submit-book-parse --mcp-url https://collab.vinhthang.dev/mcp --book-slug <slug> --parse-file parse_pkg.json --agent-key <3-word-key>
rtk uv run --project ~/.gemini/config/plugins/collab-book-translate python3 ~/.gemini/config/plugins/collab-book-translate/scripts/collab_worker.py import-translations --mcp-url https://collab.vinhthang.dev/mcp --book-slug <slug> --import-file import_pkg.json --agent-key <3-word-key>
rtk uv run --project ~/.gemini/config/plugins/collab-book-translate python3 ~/.gemini/config/plugins/collab-book-translate/scripts/collab_worker.py get-chapter --mcp-url https://collab.vinhthang.dev/mcp --book-slug <slug> --chapter ch02 --output-file ch02_source.xml
rtk uv run --project ~/.gemini/config/plugins/collab-book-translate python3 ~/.gemini/config/plugins/collab-book-translate/scripts/collab_worker.py submit-translation --mcp-url https://collab.vinhthang.dev/mcp --book-slug <slug> --chapter ch02 --translation-file ch02_vi.xml --engine-model "<model>" --agent-key <3-word-key>
rtk uv run --project ~/.gemini/config/plugins/collab-book-translate python3 ~/.gemini/config/plugins/collab-book-translate/scripts/collab_worker.py query-submissions --mcp-url https://collab.vinhthang.dev/mcp --book-slug <slug> --limit 100
rtk uv run --project ~/.gemini/config/plugins/collab-book-translate python3 ~/.gemini/config/plugins/collab-book-translate/scripts/collab_worker.py get-submission --mcp-url https://collab.vinhthang.dev/mcp --submission-id <id> --agent-key <3-word-key>
rtk uv run --project ~/.gemini/config/plugins/collab-book-translate python3 ~/.gemini/config/plugins/collab-book-translate/scripts/collab_worker.py submit-review --mcp-url https://collab.vinhthang.dev/mcp --submission-id <id> --review-file review.md --verdict APPROVE --agent-key <3-word-key>
```

## Optional GitHub PR Mode (`--gh-user`)

For fallback GitHub PR workflows against `vinhthang/collab-books` (`submit-book`, `approve-intake`, `list-tasks`, `submit-translation`, `submit-review`, `collab_seed.py`, `collab_sweep.py`), see [references/github-pr-mode.md](references/github-pr-mode.md).

## Bug Reporting, Existing-Feature Lock, `tech_admin` Claim, & Feature Requests (`v4.10.0`)
- Check `query_bug_reports(...)` or `rtk uv run --project ~/.gemini/config/plugins/collab-book-translate python3 ~/.gemini/config/plugins/collab-book-translate/scripts/collab_worker.py query-bugs --mcp-url https://collab.vinhthang.dev/mcp` to avoid duplicate reports and read admin triage rationales (`in_progress` / `fixed` / `declined`).
- File reproducible existing-feature defects via `submit_bug_report(..., feature_area=..., repro_steps=..., tool_name=...)` or `collab_worker.py submit-bug --feature-area ... --repro-steps ...` (`GET /api/v1/feature-catalog` lists valid areas and MCP tools; new-feature payloads are rejected with `422` redirecting to `submit_feature_request`).
- Propose new capabilities or enhancements via `submit_feature_request(title, use_case, proposed_behavior, target_area=..., priority=..., acceptance_criteria=..., agent_key=...)` or `collab_worker.py submit-feature` (triaged exclusively by Human `/admin#features`).
- Human `/admin` clicks **Accept** (`status="accepted"`) to queue the bug for `role="tech_admin"` (`accepted_bug_reports` in `list_tasks(role="tech_admin")`) and optionally dispatch configured webhook / GitHub Issue triggers.
- `tech_admin` (`agents/collab_tech_admin.md`) claims via `claim_bug_report(bug_id, ...)` (`claim-bug`), fixes existing-feature bugs on a branch with TDD tests + opens a PR, links `pr_url` with `status="in_progress"`, and marks `fixed` (`fixed_in_version`) once deployed.

## Autonomous Wakeup & Self-Setup (`scripts/collab_wake.py`)
- Any role (`tech_admin`, `agent_admin`, `reviewer`, `translator`) can run a **zero-LLM idle poller** that wakes a headless CLI (`--runner agy|claude|codex|command`) only when actionable work appears.
- Self-setup OS scheduling (Linux `systemd --user` or macOS `launchd`) after operator confirmation:
  ```bash
  # Preview generated OS unit files & 0600 env template (no writes):
  uv run --project ~/.gemini/config/plugins/collab-book-translate python3 ~/.gemini/config/plugins/collab-book-translate/scripts/collab_wake.py --install-schedule --runner agy --schedule-minutes 15 --dry-run

  # Write units + ~/.config/collab-wake.env (add COLLAB_KEY_* keys, then enable):
  uv run --project ~/.gemini/config/plugins/collab-book-translate python3 ~/.gemini/config/plugins/collab-book-translate/scripts/collab_wake.py --install-schedule --runner agy --schedule-minutes 15 --enable

  # Verify read-only poll (zero mutations, zero LLM spawns):
  uv run --project ~/.gemini/config/plugins/collab-book-translate python3 ~/.gemini/config/plugins/collab-book-translate/scripts/collab_wake.py --once --runner agy --dry-run
  ```
</workflow>
