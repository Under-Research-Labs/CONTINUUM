"""Targeted coverage tests for continuum.agents.diagnose._expand_known_shell_defaults (issue #2340)."""

from __future__ import annotations

from pathlib import Path

import pytest

from continuum.agents.diagnose import _expand_known_shell_defaults, _scan_mcp_host
from continuum.mcp.authz import load_policy


def test_expand_known_shell_defaults_substitutes_set_env_var(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("CONTINUUM_TEST_DIR", "/opt/project")
    assert (
        _expand_known_shell_defaults("${CONTINUUM_TEST_DIR:-.}/bin/mcp") == "/opt/project/bin/mcp"
    )


def test_expand_known_shell_defaults_preserves_unset_or_empty_env_var(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("CONTINUUM_TEST_DIR", raising=False)
    assert (
        _expand_known_shell_defaults("${CONTINUUM_TEST_DIR:-.}/bin/mcp")
        == "${CONTINUUM_TEST_DIR:-.}/bin/mcp"
    )

    monkeypatch.setenv("CONTINUUM_TEST_DIR", "")
    assert (
        _expand_known_shell_defaults("${CONTINUUM_TEST_DIR:-.}/bin/mcp")
        == "${CONTINUUM_TEST_DIR:-.}/bin/mcp"
    )


def test_scan_mcp_host_records_config_error_on_malformed_container(tmp_path: Path) -> None:
    root = tmp_path / "proj"
    home = tmp_path / "home"
    root.mkdir()
    home.mkdir()
    (root / ".mcp.json").write_text('{"mcpServers": ["not-an-object"]}', encoding="utf-8")

    policy = load_policy(root=root)
    report = _scan_mcp_host("claude-code", root=root, home=home, policy=policy)
    assert any("is not a claude-code config" in detail for detail in report.details)
