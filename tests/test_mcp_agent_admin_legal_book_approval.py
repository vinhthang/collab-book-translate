"""REQ-090 storage: the legal-verification columns migrate onto legacy books tables (the approval gate itself is retired by REQ-103)."""

from __future__ import annotations

import sqlite3
import subprocess
from pathlib import Path

import pytest

from scripts.mcp_server.config import McpServerConfig
from scripts.mcp_server.db import CollabStore


def _make_cfg(tmp_path: Path) -> McpServerConfig:
    bare_remote = tmp_path / "remote" / "collab-books.git"
    bare_remote.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init", "--bare", "-b", "main", str(bare_remote)], check=True, capture_output=True)

    work_repo = tmp_path / "work" / "collab-books"
    work_repo.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "-C", str(work_repo), "init", "-b", "main"], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(work_repo), "remote", "add", "origin", str(bare_remote)], check=True, capture_output=True)
    (work_repo / "README.md").write_text("# Collab Books\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(work_repo), "add", "README.md"], check=True, capture_output=True)
    subprocess.run(
        ["git", "-C", str(work_repo), "-c", "user.name=Bot", "-c", "user.email=b@e.com", "commit", "-m", "init"],
        check=True,
        capture_output=True,
    )
    subprocess.run(["git", "-C", str(work_repo), "push", "-u", "origin", "main"], check=True, capture_output=True)

    return McpServerConfig(
        database_url="",
        sqlite_path=tmp_path / "collab_mcp.db",
        books_repo_dir=work_repo,
        books_repo_full_name="vinhthang/collab-books",
        review_server_url="https://review.vinhthang.dev",
        review_bearer_token="rev-token",
        collab_admin_token="admin-secret-token",
        admin_emails=frozenset({"admin@vinhthang.dev"}),
        trust_admin_sso_header=True,
        github_token="",
        bot_git_name="Bot",
        bot_git_email="bot@vinhthang.dev",
        anon_read_rpm=500,
        anon_write_rpm=100,
        agent_write_rpm=200,
    )


def test_store_book_legal_verification_migration_and_crud(tmp_path: Path) -> None:
    cfg = _make_cfg(tmp_path)
    # Pre-seed legacy books table WITHOUT legal_verified_by / legal_verified_at / legal_verification_note
    conn = sqlite3.connect(cfg.sqlite_path)
    conn.execute(
        """
        CREATE TABLE books (
            slug TEXT PRIMARY KEY,
            title TEXT NOT NULL,
            author TEXT NOT NULL,
            source_lang TEXT NOT NULL,
            target_lang TEXT NOT NULL,
            genre TEXT NOT NULL,
            license_id TEXT NOT NULL,
            license_url TEXT NOT NULL,
            status TEXT NOT NULL,
            glossary_sha TEXT NOT NULL,
            book_record_json TEXT NOT NULL,
            brief_json TEXT NOT NULL DEFAULT '{}',
            manifest_json TEXT NOT NULL,
            source_text TEXT NOT NULL DEFAULT '',
            source_filename TEXT NOT NULL DEFAULT 'source.md',
            proposed_by TEXT NOT NULL,
            release_tag TEXT NOT NULL DEFAULT '',
            release_url TEXT NOT NULL DEFAULT '',
            access_mode TEXT NOT NULL DEFAULT 'public',
            allowed_agents_json TEXT NOT NULL DEFAULT '[]',
            approval_mode TEXT NOT NULL DEFAULT 'auto',
            proposed_chapters_json TEXT NOT NULL DEFAULT '[]',
            updated_at TEXT NOT NULL
        )
        """
    )
    conn.commit()
    conn.close()

    store = CollabStore(cfg)
    try:
        store.init_db()
        store.upsert_book(
            slug="legacy-pd-book",
            title="Legacy PD Book",
            author="Classic Author",
            source_lang="en",
            target_lang="vi",
            genre="literary",
            license_id="public-domain",
            license_url="https://www.gutenberg.org/ebooks/123",
            status="pending_approval",
            glossary_sha="",
            book_record={},
            manifest={"title": "Legacy PD Book"},
            proposed_by="contrib-1",
            source_text="# Ch 1\n\nOnce upon a time.",
        )

        updated = store.set_book_legal_verification(
            slug="legacy-pd-book",
            verified_by="agent:coord-legal",
            verification_note="Verified Gutenberg public-domain text; author died 1905.",
        )
        assert updated["legal_verified_by"] == "agent:coord-legal"
        assert updated["legal_verified_at"]
        assert "Gutenberg public-domain" in updated["legal_verification_note"]

        summary = {b["slug"]: b for b in store.list_books_summary(include_pending=True, include_admin_fields=True)}
        assert summary["legacy-pd-book"]["legal_verified_by"] == "agent:coord-legal"
        assert "Gutenberg public-domain" in summary["legacy-pd-book"]["legal_verification_note"]

        with pytest.raises(KeyError):
            store.set_book_legal_verification(
                slug="nonexistent-slug",
                verified_by="agent:coord-legal",
                verification_note="Verified.",
            )
    finally:
        store.close()
