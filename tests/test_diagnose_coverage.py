"""Coverage for ``continuum.agents.diagnose`` host scanning (issue #2272).

Pins the malformed-container arm in ``_scan_mcp_host``: a settings file whose
servers container is the wrong shape is reported in the details and stepped
over, never a crash.
"""

from __future__ import annotations

import json
from pathlib import Path

from continuum.agents import diagnose
from continuum.mcp.authz import AuthorizationPolicy


def _policy_for(host: str) -> AuthorizationPolicy:
    return AuthorizationPolicy(allowed=[host])


def test_scan_mcp_host_reports_a_malformed_dict_container(tmp_path: Path) -> None:
    """A dict-typed container holding a string is reported, not fatal (#2272)."""

    root = tmp_path / "project"
    home = tmp_path / "home"
    root.mkdir()
    home.mkdir()
    path = root / ".cursor" / "mcp.json"
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({"mcpServers": "not-an-object"}), encoding="utf-8")

    report = diagnose._scan_mcp_host("cursor", root=root, home=home, policy=_policy_for("cursor"))

    assert report.wired is False
    assert any("is not a cursor config" in detail for detail in report.details)


def test_scan_mcp_host_reports_a_malformed_list_container(tmp_path: Path) -> None:
    """A list-typed container holding a mapping is reported, not fatal (#2272)."""

    root = tmp_path / "project"
    home = tmp_path / "home"
    root.mkdir()
    home.mkdir()
    path = root / ".continue" / "config.yaml"
    path.parent.mkdir(parents=True)
    path.write_text("mcpServers:\n  name: continuum-mcp\n", encoding="utf-8")

    report = diagnose._scan_mcp_host(
        "continue", root=root, home=home, policy=_policy_for("continue")
    )

    assert report.wired is False
    assert any("is not a continue config" in detail for detail in report.details)
