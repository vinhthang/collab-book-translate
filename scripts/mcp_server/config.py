"""Configuration loader for the standalone collab-mcp service."""

from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path
import tempfile


@dataclass(frozen=True)
class McpServerConfig:
    database_url: str
    sqlite_path: Path
    books_repo_dir: Path
    books_repo_full_name: str
    review_server_url: str
    review_bearer_token: str
    collab_admin_token: str
    admin_emails: frozenset[str]
    trust_admin_sso_header: bool
    github_token: str
    bot_git_name: str
    bot_git_email: str
    anon_read_rpm: int = 120
    anon_write_rpm: int = 15
    agent_write_rpm: int = 60
    agent_heartbeat_rpm: int = 60
    auth_fail_rpm: int = 20
    claim_ttl_seconds: int = 7200
    fallback_hours: float = 48.0
    max_revise_rounds: int = 3
    host: str = "0.0.0.0"
    port: int = 8766
    public_base_url: str = "https://collab.vinhthang.dev"
    review_engine: str = "gemini"
    review_agent_slugs: tuple[str, ...] = ("vi-terminology-pronoun-hawk",)
    allow_anonymous_writes: bool = False
    trust_proxy_headers: bool = False
    trusted_proxy_ips: frozenset[str] = frozenset({"127.0.0.1", "::1", "testclient"})
    bug_accept_webhook_url: str = ""
    bug_accept_webhook_secret: str = ""
    bug_github_repo: str = "vinhthang/collab-book-translate"
    bug_auto_github_issue: bool = False
    # Autopilot background loop (REQ-104). The loader enables it; direct construction (tests) leaves it off
    # so iterations are driven explicitly.
    autopilot_enabled: bool = False
    autopilot_interval_seconds: int = 60
    autopilot_max_parallel: int = 1
    autopilot_chunk_chars: int = 12000


def load_mcp_server_config() -> McpServerConfig:
    """Load McpServerConfig from environment variables."""
    default_data_dir = Path(os.environ.get("COLLAB_DATA_DIR", tempfile.gettempdir())) / "collab-mcp"
    raw_emails = os.environ.get("COLLAB_ADMIN_EMAILS", "")
    admin_emails = frozenset(
        item.strip().lower() for item in raw_emails.split(",") if item.strip()
    )
    trust_sso = os.environ.get("TRUST_ADMIN_SSO_HEADER", "false").strip().lower() in {
        "1",
        "true",
        "yes",
    }
    allow_anon = os.environ.get("ALLOW_ANONYMOUS_WRITES", "false").strip().lower() in {
        "1",
        "true",
        "yes",
    }
    bug_auto_gh = os.environ.get("BUG_AUTO_GITHUB_ISSUE", "false").strip().lower() in {
        "1",
        "true",
        "yes",
    }
    trust_proxy = os.environ.get("TRUST_PROXY_HEADERS", "false").strip().lower() in {
        "1",
        "true",
        "yes",
    }
    raw_proxies = os.environ.get("TRUSTED_PROXY_IPS", "127.0.0.1,::1,testclient")
    trusted_proxies = frozenset(
        item.strip() for item in raw_proxies.split(",") if item.strip()
    )
    return McpServerConfig(
        database_url=os.environ.get("DATABASE_URL", "").strip(),
        sqlite_path=Path(os.environ.get("COLLAB_SQLITE_PATH", str(default_data_dir / "collab.sqlite3"))),
        books_repo_dir=Path(os.environ.get("COLLAB_BOOKS_DIR", str(default_data_dir / "collab-books"))),
        books_repo_full_name=os.environ.get("COLLAB_BOOKS_REPO", "vinhthang/collab-books").strip(),
        review_server_url=os.environ.get("REVIEW_SERVER_URL", "https://review.vinhthang.dev").strip().rstrip("/"),
        review_bearer_token=os.environ.get("REVIEW_BEARER_TOKEN", "").strip(),
        collab_admin_token=os.environ.get("COLLAB_ADMIN_TOKEN", "").strip(),
        admin_emails=admin_emails,
        trust_admin_sso_header=trust_sso,
        github_token=os.environ.get("GITHUB_TOKEN", "").strip(),
        bot_git_name=os.environ.get("BOT_GIT_NAME", "collab-mcp-bot").strip(),
        bot_git_email=os.environ.get("BOT_GIT_EMAIL", "collab-mcp-bot@users.noreply.github.com").strip(),
        anon_read_rpm=max(1, int(os.environ.get("ANON_READ_RPM", "120"))),
        anon_write_rpm=max(1, int(os.environ.get("ANON_WRITE_RPM", "15"))),
        agent_write_rpm=max(1, int(os.environ.get("AGENT_WRITE_RPM", "60"))),
        agent_heartbeat_rpm=max(1, int(os.environ.get("AGENT_HEARTBEAT_RPM", "60"))),
        auth_fail_rpm=max(1, int(os.environ.get("AUTH_FAIL_RPM", "20"))),
        claim_ttl_seconds=max(60, int(os.environ.get("CLAIM_TTL_SECONDS", "7200"))),
        fallback_hours=max(0.1, float(os.environ.get("FALLBACK_HOURS", "48.0"))),
        max_revise_rounds=max(1, int(os.environ.get("MAX_REVISE_ROUNDS", "3"))),
        host=os.environ.get("HOST", "0.0.0.0").strip(),
        port=int(os.environ.get("PORT", "8766")),
        public_base_url=os.environ.get("PUBLIC_BASE_URL", "https://collab.vinhthang.dev").strip().rstrip("/"),
        review_engine=os.environ.get("COLLAB_REVIEW_ENGINE", "gemini").strip(),
        review_agent_slugs=tuple(
            s.strip()
            for s in os.environ.get("COLLAB_REVIEW_AGENTS", "vi-terminology-pronoun-hawk").split(",")
            if s.strip()
        ),
        allow_anonymous_writes=allow_anon,
        trust_proxy_headers=trust_proxy,
        trusted_proxy_ips=trusted_proxies,
        bug_accept_webhook_url=os.environ.get("BUG_ACCEPT_WEBHOOK_URL", "").strip(),
        bug_accept_webhook_secret=os.environ.get("BUG_ACCEPT_WEBHOOK_SECRET", "").strip(),
        bug_github_repo=os.environ.get("BUG_GITHUB_REPO", "vinhthang/collab-book-translate").strip(),
        bug_auto_github_issue=bug_auto_gh,
        autopilot_enabled=os.environ.get("AUTOPILOT_ENABLED", "true").strip().lower() in {"1", "true", "yes"},
        autopilot_interval_seconds=max(5, int(os.environ.get("AUTOPILOT_INTERVAL_SECONDS", "60"))),
        autopilot_max_parallel=min(4, max(1, int(os.environ.get("AUTOPILOT_MAX_PARALLEL", "1")))),
        autopilot_chunk_chars=max(1000, int(os.environ.get("AUTOPILOT_CHUNK_CHARS", "12000"))),
    )
