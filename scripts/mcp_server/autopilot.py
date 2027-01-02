"""Autopilot loop: translate and review open chapters without any human step (REQ-104, REQ-106).

Each iteration first re-finalizes PASS submissions whose git sync failed, then picks open chapters in
book-creation order (``ch01`` first, so the seed chapter unlocks the rest) and runs one translate-and-review
attempt per chapter. Operational failures only delay the next attempt; they never fail a chapter.
"""

from __future__ import annotations

import logging
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import Any

from scripts.mcp_server.service import is_unreviewed_import

logger = logging.getLogger(__name__)

BACKOFF_BASE_SECONDS = 60.0
BACKOFF_CAP_SECONDS = 1800.0
_OPERATIONAL_SUMMARY_PREFIX = "[Operational specialist"
_BLOCKING_SUBMISSION_STATUSES = frozenset({"evaluating", "pending_admin_approval", "pending_review"})

ChapterKey = tuple[str, str]


@dataclass
class AutopilotState:
    lock: threading.Lock = field(default_factory=threading.Lock)
    in_flight: set[ChapterKey] = field(default_factory=set)
    failures: dict[ChapterKey, int] = field(default_factory=dict)
    next_attempt: dict[ChapterKey, float] = field(default_factory=dict)
    attempts: dict[ChapterKey, int] = field(default_factory=dict)


_STATE_GUARD = threading.Lock()


def state_for(service: Any) -> AutopilotState:
    with _STATE_GUARD:
        state = getattr(service, "_autopilot_state", None)
        if state is None:
            state = AutopilotState()
            service._autopilot_state = state
        return state


def backoff_seconds(consecutive_failures: int) -> float:
    n = max(1, int(consecutive_failures))
    return min(BACKOFF_CAP_SECONDS, BACKOFF_BASE_SECONDS * (2 ** (n - 1)))


def next_attempt_at(service: Any, book_slug: str, chapter_id: str) -> float:
    return state_for(service).next_attempt.get((book_slug, chapter_id), 0.0)


def _record_failure(state: AutopilotState, key: ChapterKey, now: float) -> None:
    with state.lock:
        n = state.failures.get(key, 0) + 1
        state.failures[key] = n
        state.next_attempt[key] = now + backoff_seconds(n)


def _record_progress(state: AutopilotState, key: ChapterKey) -> None:
    with state.lock:
        state.failures.pop(key, None)
        state.next_attempt.pop(key, None)


def _select_chapters(service: Any, state: AutopilotState, now: float) -> list[ChapterKey]:
    store = service.store
    books = [b for b in store.list_books() if b["status"] == "active"]
    books.sort(key=lambda b: (str(b.get("created_at") or ""), b["slug"]))
    candidates: list[ChapterKey] = []
    for book in books:
        chapters = [c for c in store.list_chapters(book["slug"]) if c["status"] == "open"]
        chapters.sort(key=lambda c: (0 if c["chapter_id"] == "ch01" else 1, int(c["chapter_num"])))
        for ch in chapters:
            claimer = str(ch.get("claimed_by") or "")
            if claimer and claimer != service.autopilot_context().actor_id and float(ch.get("claim_expires_at") or 0) > now:
                continue
            subs = store.list_submissions(book_slug=book["slug"], chapter_id=ch["chapter_id"])
            if any(s["status"] in _BLOCKING_SUBMISSION_STATUSES and not is_unreviewed_import(s) for s in subs):
                continue
            candidates.append((book["slug"], ch["chapter_id"]))

    picked: list[ChapterKey] = []
    with state.lock:
        room = max(0, int(service.cfg.autopilot_max_parallel) - len(state.in_flight))
        for key in candidates:
            if len(picked) >= room:
                break
            if key in state.in_flight or state.next_attempt.get(key, 0.0) > now:
                continue
            state.in_flight.add(key)
            picked.append(key)
    return picked


def _finalize_pending(service: Any, state: AutopilotState, now: float, results: dict[str, list[str]]) -> None:
    for sub in service.pending_finalize_submissions():
        key = (str(sub["book_slug"]), str(sub["chapter_id"]))
        with state.lock:
            if key in state.in_flight or state.next_attempt.get(key, 0.0) > now:
                continue
            state.in_flight.add(key)
        try:
            service.finalize_pending_submission(str(sub["id"]))
        except Exception as exc:
            logger.warning("Autopilot finalize retry failed for %s/%s: %s", key[0], key[1], exc)
            _record_failure(state, key, now)
            results["retrying"].append(f"{key[0]}/{key[1]}")
        else:
            _record_progress(state, key)
            results["accepted"].append(f"{key[0]}/{key[1]}")
        finally:
            with state.lock:
                state.in_flight.discard(key)


def _attempt(service: Any, state: AutopilotState, key: ChapterKey, now: float, results: dict[str, list[str]]) -> None:
    label = f"{key[0]}/{key[1]}"
    with state.lock:
        state.attempts[key] = state.attempts.get(key, 0) + 1
    try:
        sub = service.autopilot_translate_chapter(book_slug=key[0], chapter_id=key[1])
    except Exception as exc:
        logger.warning("Autopilot attempt for %s failed operationally; retrying later: %s", label, exc)
        _record_failure(state, key, now)
        results["retrying"].append(label)
        return
    finally:
        with state.lock:
            state.in_flight.discard(key)
    status = str(sub.get("status") or "")
    operational = (
        status == "remediation_required"
        and not sub.get("workstream_id")
        and str(sub.get("judge_summary") or "").startswith(_OPERATIONAL_SUMMARY_PREFIX)
    )
    if operational:
        _record_failure(state, key, now)
        results["retrying"].append(label)
        return
    _record_progress(state, key)
    results["accepted" if status == "accepted" else "revising"].append(label)


def run_iteration(service: Any, *, now: float | None = None) -> dict[str, list[str]]:
    """One autopilot pass. ``now`` is injectable so tests can drive backoff deterministically."""
    ts = time.time() if now is None else float(now)
    state = state_for(service)
    results: dict[str, list[str]] = {"accepted": [], "revising": [], "retrying": []}
    _finalize_pending(service, state, ts, results)
    picked = _select_chapters(service, state, ts)
    if len(picked) <= 1:
        for key in picked:
            _attempt(service, state, key, ts, results)
    else:
        with ThreadPoolExecutor(max_workers=len(picked), thread_name_prefix="autopilot") as pool:
            for fut in [pool.submit(_attempt, service, state, key, ts, results) for key in picked]:
                fut.result()
    return results


def start_autopilot_thread(service: Any, *, stop_event: threading.Event | None = None) -> threading.Thread | None:
    """Start the background loop when ``cfg.autopilot_enabled``; returns ``None`` otherwise."""
    if not service.cfg.autopilot_enabled:
        return None
    stop = stop_event or threading.Event()

    def _loop() -> None:
        while not stop.is_set():
            try:
                res = run_iteration(service)
                if any(res.values()):
                    logger.info("Autopilot iteration: %s", res)
            except Exception:
                logger.exception("Autopilot iteration crashed; continuing")
            stop.wait(float(service.cfg.autopilot_interval_seconds))

    thread = threading.Thread(target=_loop, name="autopilot", daemon=True)
    thread.start()
    return thread
