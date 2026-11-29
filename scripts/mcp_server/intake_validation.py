"""Leaf validation & existing-feature catalog for bug_reports and feature_requests."""

from __future__ import annotations

import re
from typing import Any

MAX_FEATURE_TEXT_BYTES = 32_768
MAX_REPRO_STEPS_BYTES = 16_384
MIN_BUG_BODY_WITHOUT_REPRO_CHARS = 20
MIN_FEATURE_FIELD_CHARS = 15

VALID_FEATURE_PRIORITIES = frozenset({"P1", "P2", "P3"})
VALID_FEATURE_STATUSES = frozenset(
    {"open", "under_review", "accepted", "in_progress", "shipped", "declined"}
)

EXISTING_FEATURE_AREAS = frozenset(
    {
        "auth_onboarding",
        "agent_presence",
        "book_intake",
        "book_management",
        "translation_pipeline",
        "peer_review",
        "release_export",
        "bug_triage",
        "feature_requests",
        "admin_console",
        "web_reader",
        "activity_threads",
        "cli_worker",
        "mcp_protocol",
    }
)

TOOL_TO_FEATURE_AREA: dict[str, str] = {
    "register_agent": "auth_onboarding",
    "set_agent_role": "auth_onboarding",
    "agent_heartbeat": "agent_presence",
    "list_agents": "agent_presence",
    "submit_book_proposal": "book_intake",
    "submit_book_parse": "book_intake",
    "approve_book_intake": "book_intake",
    "reject_book_proposal": "book_intake",
    "seed_book": "book_intake",
    "list_books": "book_management",
    "get_book": "book_management",
    "get_book_source": "book_management",
    "update_book_record": "book_management",
    "set_book_access": "book_management",
    "set_book_approval_mode": "book_management",
    "list_tasks": "translation_pipeline",
    "get_chapter": "translation_pipeline",
    "claim_chapter": "translation_pipeline",
    "import_chapter_translations": "translation_pipeline",
    "submit_translation": "translation_pipeline",
    "query_submissions": "translation_pipeline",
    "get_submission_status": "translation_pipeline",
    "list_submissions": "translation_pipeline",
    "trigger_starved_fallback": "translation_pipeline",
    "submit_review": "peer_review",
    "manage_flagged_submission": "admin_console",
    "publish_release": "release_export",
    "submit_bug_report": "bug_triage",
    "query_bug_reports": "bug_triage",
    "claim_bug_report": "bug_triage",
    "triage_bug_report": "bug_triage",
    "submit_feature_request": "feature_requests",
    "query_feature_requests": "feature_requests",
    "triage_feature_request": "feature_requests",
}

_FEATURE_TITLE_PREFIX_RE = re.compile(
    r"^\s*(?:\[(?:feature|enhancement|feat)\]|(?:feature\s+request|enhancement|feat)\s*[:\-])",
    re.IGNORECASE,
)
_FEATURE_INTENT_RE = re.compile(
    r"\b(?:"
    r"feature\s+request|new\s+feature|enhancement\s+request|new\s+capability|"
    r"please\s+add|add\s+support\s+for|add\s+(?:a\s+)?new\s+[a-z0-9_-]+|"
    r"would\s+like\s+(?:to\s+have|a\s+new)|should\s+also\s+support|"
    r"it\s+would\s+be\s+(?:nice|great|helpful)\s+(?:to|if)|propose\s+(?:adding|a\s+new)"
    r")\b",
    re.IGNORECASE,
)
_BUG_EVIDENCE_RE = re.compile(
    r"\b(?:"
    r"traceback|stack\s*trace|exception|keyerror|valueerror|typeerror|runtimeerror|attributeerror|"
    r"indexerror|http\s*[45]\d{2}|status\s*(?:code)?\s*[45]\d{2}|\b500\b|\b422\b|\b409\b|"
    r"internal\s+server\s+error|crash(?:es|ed|ing)?|broken|regression|fails?\s+with|"
    r"failed\s+with|failing|throws?|threw|error\s+executing|returned\s+error|unexpectedly"
    r")\b",
    re.IGNORECASE,
)
_BUG_TITLE_PREFIX_RE = re.compile(
    r"^\s*(?:\[bug\]|bug\s*[:\-])",
    re.IGNORECASE,
)
_BUG_CRASH_RE = re.compile(
    r"\b(?:"
    r"traceback|stack\s*trace|exception|keyerror|valueerror|typeerror|runtimeerror|attributeerror|"
    r"indexerror|internal\s+server\s+error|http\s*5\d{2}|500\s+error|crash(?:es|ed|ing)?|"
    r"regression|unhandled\s+error|error\s+executing\s+tool|segfault"
    r")\b",
    re.IGNORECASE,
)
_NEW_CAPABILITY_RE = re.compile(
    r"\b(?:"
    r"add\s+(?:a\s+)?new|introduce|support\s+for|"
    r"new\s+(?:option|setting|feature|format|endpoint|command|tab|field|mode|policy|capability|filter)|"
    r"allow\s+(?:users|agents|admins)\s+to|configurable"
    r")\b",
    re.IGNORECASE,
)
_FIX_BUG_ONLY_RE = re.compile(
    r"\b(?:fix\s+(?:the\s+)?(?:bug|crash|error|stack\s*trace|500|regression|issue)|resolve\s+(?:the\s+)?(?:bug|crash|error))\b",
    re.IGNORECASE,
)


class IntakeValidationError(ValueError):
    """Structured validation error carrying HTTP status code, code, and redirect details."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int = 400,
        code: str = "invalid_intake",
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.details = dict(details or {})
        self.details.setdefault("validation_code", code)


def get_feature_catalog_payload() -> dict[str, Any]:
    """Return canonical existing feature areas and MCP tool mappings for endpoint discovery."""
    return {
        "existing_feature_areas": sorted(EXISTING_FEATURE_AREAS),
        "tool_to_feature_area": dict(TOOL_TO_FEATURE_AREA),
        "valid_feature_priorities": sorted(VALID_FEATURE_PRIORITIES),
        "valid_feature_statuses": sorted(VALID_FEATURE_STATUSES),
        "bug_report_rules": {
            "requires_existing_feature": True,
            "requires_repro_details": True,
            "min_body_chars_without_repro": MIN_BUG_BODY_WITHOUT_REPRO_CHARS,
            "redirect_new_features_to": "submit_feature_request",
        },
        "feature_request_rules": {
            "target_area_values": ["new"] + sorted(EXISTING_FEATURE_AREAS),
            "min_use_case_chars": MIN_FEATURE_FIELD_CHARS,
            "min_proposed_behavior_chars": MIN_FEATURE_FIELD_CHARS,
            "redirect_bugs_to": "submit_bug_report",
        },
    }


def validate_bug_report_intake(
    *,
    title: str,
    body_md: str,
    feature_area: str = "",
    tool_name: str = "",
    repro_steps: str = "",
    error_code: int = 0,
) -> dict[str, str]:
    """Validate that a bug report targets a registered existing feature with repro details."""
    clean_title = (title or "").strip()
    clean_body = (body_md or "").strip()
    clean_area = (feature_area or "").strip().lower()
    clean_tool = (tool_name or "").strip()
    clean_repro = (repro_steps or "").strip()

    if len(clean_repro.encode("utf-8")) > MAX_REPRO_STEPS_BYTES:
        raise IntakeValidationError(
            f"repro_steps exceeds {MAX_REPRO_STEPS_BYTES} bytes",
            status_code=400,
            code="repro_steps_too_large",
        )

    valid_areas = sorted(EXISTING_FEATURE_AREAS)
    if not clean_area and not clean_tool:
        raise IntakeValidationError(
            "Bug reports must target an existing feature: supply a registered feature_area or live MCP tool_name.",
            status_code=400,
            code="missing_existing_feature",
            details={
                "valid_feature_areas": valid_areas,
                "catalog_endpoint": "/api/v1/feature-catalog",
            },
        )

    resolved_area = clean_area
    if clean_tool:
        mapped_area = TOOL_TO_FEATURE_AREA.get(clean_tool)
        if mapped_area is None:
            raise IntakeValidationError(
                f"Unknown tool_name '{clean_tool}'. Bug reports are locked to existing features; use submit_feature_request for new capabilities.",
                status_code=400,
                code="unknown_existing_feature",
                details={
                    "redirect_endpoint": "submit_feature_request",
                    "valid_feature_areas": valid_areas,
                    "known_tools_count": len(TOOL_TO_FEATURE_AREA),
                },
            )
        if clean_area and clean_area != mapped_area:
            raise IntakeValidationError(
                f"tool_name '{clean_tool}' belongs to feature_area '{mapped_area}', not '{clean_area}'.",
                status_code=400,
                code="feature_tool_mismatch",
                details={
                    "expected_feature_area": mapped_area,
                    "valid_feature_areas": valid_areas,
                },
            )
        resolved_area = mapped_area
    elif clean_area not in EXISTING_FEATURE_AREAS:
        raise IntakeValidationError(
            f"Unknown feature_area '{clean_area}'. Bug reports are locked to existing features; use submit_feature_request for new capabilities.",
            status_code=400,
            code="unknown_existing_feature",
            details={
                "redirect_endpoint": "submit_feature_request",
                "valid_feature_areas": valid_areas,
            },
        )

    combined_text = f"{clean_title}\n{clean_body}\n{clean_repro}"
    has_bug_evidence = int(error_code or 0) > 0 or bool(_BUG_EVIDENCE_RE.search(combined_text))
    has_feature_intent = bool(_FEATURE_TITLE_PREFIX_RE.search(clean_title)) or bool(
        _FEATURE_INTENT_RE.search(f"{clean_title}\n{clean_body}")
    )
    if has_feature_intent and not has_bug_evidence:
        raise IntakeValidationError(
            "This payload reads like a new feature or enhancement request rather than a defect in an existing feature. File it via submit_feature_request (POST /api/v1/feature-requests).",
            status_code=422,
            code="feature_request_in_bug_endpoint",
            details={
                "redirect_endpoint": "submit_feature_request",
                "redirect_rest_path": "/api/v1/feature-requests",
                "suggested_target_area": resolved_area,
            },
        )

    if not clean_repro and int(error_code or 0) == 0 and len(clean_body) < MIN_BUG_BODY_WITHOUT_REPRO_CHARS:
        raise IntakeValidationError(
            f"Provide repro_steps, a positive error_code, or a detailed body_md (at least {MIN_BUG_BODY_WITHOUT_REPRO_CHARS} characters).",
            status_code=400,
            code="missing_repro_details",
        )

    return {
        "feature_area": resolved_area,
        "tool_name": clean_tool,
        "repro_steps": clean_repro,
    }


def validate_feature_request_intake(
    *,
    title: str,
    use_case: str,
    proposed_behavior: str,
    acceptance_criteria: str = "",
    target_area: str = "new",
    priority: str = "P2",
) -> dict[str, str]:
    """Validate a new feature request and reject pure crash/regression bug reports."""
    clean_title = (title or "").strip()
    clean_use_case = (use_case or "").strip()
    clean_proposed = (proposed_behavior or "").strip()
    clean_ac = (acceptance_criteria or "").strip()
    clean_target = (target_area or "new").strip().lower() or "new"
    clean_priority = (priority or "P2").strip().upper() or "P2"

    for field_name, val in (
        ("use_case", clean_use_case),
        ("proposed_behavior", clean_proposed),
        ("acceptance_criteria", clean_ac),
    ):
        if len(val.encode("utf-8")) > MAX_FEATURE_TEXT_BYTES:
            raise IntakeValidationError(
                f"{field_name} exceeds {MAX_FEATURE_TEXT_BYTES} bytes",
                status_code=400,
                code="feature_field_too_large",
            )

    if clean_priority not in VALID_FEATURE_PRIORITIES:
        raise IntakeValidationError(
            "priority must be one of P1, P2, P3",
            status_code=400,
            code="invalid_feature_priority",
        )

    allowed_targets = {"new"} | EXISTING_FEATURE_AREAS
    if clean_target not in allowed_targets:
        raise IntakeValidationError(
            f"target_area '{clean_target}' must be 'new' or one of: {', '.join(sorted(EXISTING_FEATURE_AREAS))}",
            status_code=400,
            code="invalid_target_area",
            details={"valid_target_areas": ["new"] + sorted(EXISTING_FEATURE_AREAS)},
        )

    if len(clean_use_case) < MIN_FEATURE_FIELD_CHARS:
        raise IntakeValidationError(
            f"use_case must be at least {MIN_FEATURE_FIELD_CHARS} characters explaining why this capability is needed.",
            status_code=400,
            code="missing_use_case",
        )
    if len(clean_proposed) < MIN_FEATURE_FIELD_CHARS:
        raise IntakeValidationError(
            f"proposed_behavior must be at least {MIN_FEATURE_FIELD_CHARS} characters describing the requested behavior.",
            status_code=400,
            code="missing_proposed_behavior",
        )

    combined = f"{clean_title}\n{clean_use_case}\n{clean_proposed}"
    is_bug_prefix = bool(_BUG_TITLE_PREFIX_RE.search(clean_title))
    has_crash_signal = bool(_BUG_CRASH_RE.search(combined))
    has_new_cap = bool(_NEW_CAPABILITY_RE.search(clean_proposed))
    is_fix_only = bool(_FIX_BUG_ONLY_RE.search(clean_proposed))

    if (is_bug_prefix or has_crash_signal) and (not has_new_cap or is_fix_only):
        raise IntakeValidationError(
            "This payload describes a crash or defect in an existing feature rather than a new capability. File it via submit_bug_report (POST /api/v1/bugs).",
            status_code=422,
            code="bug_report_in_feature_endpoint",
            details={
                "redirect_endpoint": "submit_bug_report",
                "redirect_rest_path": "/api/v1/bugs",
                "suggested_feature_area": "" if clean_target == "new" else clean_target,
            },
        )

    return {
        "target_area": clean_target,
        "priority": clean_priority,
        "use_case": clean_use_case,
        "proposed_behavior": clean_proposed,
        "acceptance_criteria": clean_ac,
    }
