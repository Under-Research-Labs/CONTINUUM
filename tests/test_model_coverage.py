"""Coverage for ``continuum.tui.model`` view helpers (issue #2270).

Pins the two swallowed-exception arms in ``recovery_lines``: a liveness
advisory or prefix-trust check that blows up must not take the whole recovery
view down with it.
"""

from __future__ import annotations

import io
from collections.abc import Iterator
from pathlib import Path

import pytest

from continuum.actions import ActionLedger
from continuum.cli import main
from continuum.storage import SQLiteStorage
from continuum.tui import model as tui_model


def run(*argv: str) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    code = main(list(argv), out=out, err=err)
    return code, out.getvalue(), err.getvalue()


@pytest.fixture
def db(tmp_path: Path) -> str:
    return str(tmp_path / "tui.db")


@pytest.fixture
def store(db: str) -> Iterator[SQLiteStorage]:
    with SQLiteStorage(db) as s:
        yield s


@pytest.fixture
def recovery_run(db: str, store: SQLiteStorage) -> str:
    """A parent run with one live child, so the recovery view has content."""

    run("--db", db, "start", "par", "--goal", "supervise")
    run("--db", db, "start", "kid", "--goal", "work", "--parent", "par")
    ActionLedger(SQLiteStorage(db), "kid").claim("send_invoice", {}, key="invoice:I-9")
    return "par"


def test_recovery_lines_survives_a_failing_liveness_advisory(
    store: SQLiteStorage, recovery_run: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A blowing-up liveness advisory is swallowed; the view still renders (#2270)."""

    def _boom(*args: object, **kwargs: object) -> object:
        raise RuntimeError("advisory unavailable")

    monkeypatch.setattr("continuum.recovery.health.advisory_for_storage", _boom)
    lines = tui_model.recovery_lines(store, recovery_run)
    assert lines
    assert all(isinstance(line, str) for line in lines)
    assert "Recovery decision:" in "\n".join(lines)


def test_recovery_lines_survives_a_failing_prefix_trust_check(
    store: SQLiteStorage, recovery_run: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A blowing-up prefix-trust check is swallowed; the view still renders (#2270)."""

    def _boom(*args: object, **kwargs: object) -> object:
        raise RuntimeError("prefix trust unavailable")

    monkeypatch.setattr("continuum.analysis.prefix_trust.trust_over_prefix", _boom)
    lines = tui_model.recovery_lines(store, recovery_run)
    assert lines
    assert all(isinstance(line, str) for line in lines)
    assert "Recovery decision:" in "\n".join(lines)
