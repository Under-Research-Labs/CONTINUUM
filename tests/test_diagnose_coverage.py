"""Branch coverage for render_report (issue #2341).

`src/continuum/agents/diagnose.py` sits at 95.2% coverage; the two untested
lines are the hooks-surface detail filter (`continue` when a detail carries
neither "read-only" nor "bakes") and the server verdict line. These tests pin
both arms plus the remedy and no-server paths around them. Tests only: no
`src/` behaviour change.
"""

from __future__ import annotations

from typing import Any

from continuum.agents.diagnose import DoctorReport, IdeReport, render_report


def _ide(**overrides: Any) -> IdeReport:
    base: dict[str, Any] = {
        "ide": "cursor",
        "surface": "mcp",
        "wired": True,
        "stale": False,
        "degraded": False,
        "summary": "ok",
    }
    base.update(overrides)
    return IdeReport(**base)


def test_hooks_detail_without_marker_is_skipped() -> None:
    """A hooks detail with neither marker is dropped (line 677)."""
    ide = _ide(stale=True, surface="hooks", details=("restart the server",))
    assert "restart the server" not in render_report(DoctorReport(ides=(ide,)))


def test_hooks_detail_with_read_only_marker_is_shown() -> None:
    """A hooks detail mentioning read-only survives the filter."""
    ide = _ide(stale=True, surface="hooks", details=("read-only mode is on",))
    assert "read-only mode is on" in render_report(DoctorReport(ides=(ide,)))


def test_hooks_detail_with_bakes_marker_is_shown() -> None:
    """A hooks detail mentioning bakes survives the filter."""
    ide = _ide(stale=True, surface="hooks", details=("bakes the old path",))
    assert "bakes the old path" in render_report(DoctorReport(ides=(ide,)))


def test_non_hooks_details_are_all_shown() -> None:
    """The filter only applies to the hooks surface."""
    ide = _ide(stale=True, surface="mcp", details=("restart the server",))
    assert "restart the server" in render_report(DoctorReport(ides=(ide,)))


def test_remedy_line_is_shown_after_details() -> None:
    """A remedy is rendered as a fix line."""
    ide = _ide(stale=True, details=("old path",), remedy="re-run setup")
    rendered = render_report(DoctorReport(ides=(ide,)))
    assert "-> fix: re-run setup" in rendered


def test_server_healthy_line() -> None:
    """A healthy server appends the handshake-ok line (line 687)."""
    rendered = render_report(DoctorReport(ides=(_ide(),), server={"healthy": True}))
    assert "server: handshake ok." in rendered
    assert "healthy: every wired IDE is current and authorized." in rendered


def test_server_unhealthy_line() -> None:
    """An unhealthy server appends the handshake-failed line (line 687)."""
    rendered = render_report(DoctorReport(ides=(_ide(),), server={"healthy": False}))
    assert "server: handshake failed; see `continuum mcp doctor`." in rendered
    assert "not healthy:" in rendered


def test_no_server_line_when_server_is_none() -> None:
    """No server section means no server line at all."""
    assert "server:" not in render_report(DoctorReport(ides=(_ide(),)))
