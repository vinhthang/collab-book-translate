# Verification: Collab Books Autopilot Flow

Governing specification: [spec.md](./spec.md)

## Planned checks

### AC-103-1 (REQ-103)

- Method: `uv run pytest tests/test_autopilot_flow.py -k intake`:
  - propose a `CC0-1.0` book with three `#` headings;
  - propose an `all-rights-reserved` book;
  - spy on `approve_book_intake`.
- Expected outcome:
  - `201`, with both books `active` and `auto`;
  - `ch01` is `open` and the rest are `locked_seed`;
  - the non-open book has `public_corpus=False` and its files under private storage only;
  - zero approval calls (INV-1).
- Execution: Not run.

### AC-103-2 (REQ-103)

- Method: `uv run pytest tests/test_autopilot_flow.py -k "intake and (injection or chunk or empty)"`:
  - submit an injection payload;
  - submit a 30,000-character source with no headings;
  - submit an empty source.
- Expected outcome:
  - the injection payload is stored `flagged_security` with zero chapters;
  - the headingless source yields three `Part N` chapters, each `<= 12000` characters, with no paragraph split;
  - the empty source returns `422` with no book row.
- Execution: Not run.

### AC-104-1 (REQ-104)

- Method: `uv run pytest tests/test_autopilot_flow.py -k drive_to_published`: call `autopilot.run_iteration` three times on a three-chapter `active` book, with a `FakeReviewServerClient` returning `PASS` and a git repo fixture.
- Expected outcome:
  - chapters are accepted in order `ch01`, `ch02`, `ch03`;
  - the book is `published`, and a private book is `completed`;
  - zero `ADMIN` calls (INV-5).
- Execution: Not run.

### AC-104-2 (REQ-104)

- Method: `uv run pytest tests/test_autopilot_flow.py -k "skip or duplicate or disabled"`:
  - a claimed chapter and an `evaluating` chapter;
  - two `run_iteration` threads racing;
  - `AUTOPILOT_ENABLED=false`.
- Expected outcome:
  - skipped chapters get zero `translate_chapter` calls;
  - exactly one submission per chapter (INV-3);
  - the disabled flag makes zero calls.
- Execution: Not run.

### AC-105-1 (REQ-105)

- Method: `uv run pytest tests/test_autopilot_flow.py -k "accept_any_mode or revise_until_pass"`:
  - `PASS` on a `peer` book and on a `manual` book;
  - a round script `BLOCK`×4 then `PASS`;
  - capture the `translate_chapter` briefs.
- Expected outcome:
  - both books accept directly, with zero `pending_review` or `pending_admin_approval` rows;
  - the chapter ends `accepted` at `round_number=5`;
  - the round-2 brief contains the round-1 finding text.
- Execution: Not run.

### AC-105-2 (REQ-105)

- Method: `uv run pytest tests/test_autopilot_flow.py -k "no_escalation or agent_pass"`:
  - 10 `BLOCK` rounds;
  - an agent `PASS` submission.
- Expected outcome:
  - after 10 rounds the chapter is still `open` with zero `escalated_to_admin` rows, and the 11th attempt is scheduled (INV-1);
  - the agent `PASS` is accepted.
- Execution: Not run.

### AC-106-1 (REQ-106)

- Method: `uv run pytest tests/test_autopilot_flow.py -k "timeout_backoff or finalize_retry or alive_evaluating"`:
  - `translate_chapter` raises `httpx.ReadTimeout` twice and then succeeds, with an injected clock;
  - `sync_accepted_chapter` fails once;
  - an `evaluating` row with a live worker, with the clock at `+3600 s`.
- Expected outcome:
  - backoffs of `60` and `120 s`; final `accepted` with `round_number=1` (INV-2);
  - the finalize retry accepts with zero `ADMIN` calls, and the DB is never `accepted` before the push (INV-4);
  - the live `evaluating` row stays `evaluating`.
- Execution: Not run.

### AC-106-2 (REQ-106)

- Method: `uv run pytest tests/test_autopilot_flow.py -k "backoff_cap or orphan_requeue or block_counts"`:
  - 8 consecutive operational failures;
  - a new service instance over a store holding an orphaned `evaluating` row;
  - a `BLOCK` round.
- Expected outcome:
  - backoff `<= 1800 s` from the 6th failure onward;
  - the orphan is requeued with `round_number` unchanged;
  - `BLOCK` increments the round.
- Execution: Not run.

### AC-107-1 (REQ-107)

- Method: `uv run pytest tests/test_autopilot_flow.py -k migrate_mixed_store`: seed a `pending_approval` book, a `peer` book with a `PASS` `pending_review` submission, and an `escalated_to_admin` submission; run `migrate_to_autopilot` once, capturing logs.
- Expected outcome:
  - the first book is `active` with chapters;
  - the `PASS` chapter is `accepted`;
  - the escalated submission is `superseded` and its chapter `open`;
  - one log line per change.
- Execution: Not run.

### AC-107-2 (REQ-107)

- Method: `uv run pytest tests/test_autopilot_flow.py -k "migrate_idempotent or migrate_exclusions or migrate_disabled"`.
- Expected outcome:
  - the second run changes zero rows (INV-6);
  - `flagged_security` and `rejected` books are unchanged;
  - the disabled flag skips the migration.
- Execution: Not run.

### AC-108-1 (REQ-108)

- Method: `uv run pytest tests/test_autopilot_flow.py -k stall_alerts`, with last activity at `now-1801` and `now-14401`.
- Expected outcome:
  - exactly one `warning` at `1801 s` and one `critical` at `14401 s`, each naming the book and chapter;
  - attempt counts are present;
  - the state rows are byte-identical before and after.
- Execution: Not run.

### AC-108-2 (REQ-108)

- Method: `uv run pytest tests/test_autopilot_flow.py -k "stall_boundary or all_accepted or public_scope"`.
- Expected outcome:
  - no alert at exactly `1800 s`;
  - none for an all-accepted book;
  - public scope omits private books and handles.
- Execution: Not run.

## Execution evidence

No checks have been executed.

## Real-world observations

No real-world confirmation has been recorded.
