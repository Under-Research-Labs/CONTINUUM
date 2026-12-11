from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from continuum.actions import idempotency as idemp_mod
from continuum.actions.idempotency import _resolve_via_ledger
from continuum.models import ActionStatus
from continuum.security.hashing import stable_hash


def test_action_status_import_error_returns_none(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Covers lines 684-685: if ActionStatus import fails, return None.
    real_import = __import__

    def fake_import(name: str, *args: Any, **kwargs: Any) -> Any:
        if name == "continuum.models":
            raise ImportError("cannot import ActionStatus")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr("builtins.__import__", fake_import)

    ledger = {
        "1": {
            "action_type": "send_email",
            "arguments": {"invoice_id": "INV-101"},
            "status": "completed",
        }
    }
    result = _resolve_via_ledger(
        "send_email",
        {"invoice_id": "INV-101"},
        volatile=(),
        ledger=ledger,
    )
    assert result is None


def test_empty_anchored_leaves_returns_none(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Covers line 804: when anchored_leaves becomes empty after stripping run_id.
    ledger = SimpleNamespace(
        run_id="RUN-500",
        _replay=lambda: {
            "1": {
                "action_type": "sync_record",
                "arguments": {"record_id": "RUN-500"},
                "status": ActionStatus.COMPLETED,
            }
        },
    )
    # Bypass incoming/known run_id strip so a match is found, then strip at anchor step.
    monkeypatch.setattr(idemp_mod, "leaf_tokens", lambda tokens: frozenset({"INV-9"}) if len(tokens) == 1 else frozenset())

    result = _resolve_via_ledger(
        "sync_record",
        {"record_id": "INV-9"},
        volatile=(),
        ledger=ledger,
    )
    assert result is None


def test_empty_canonical_tokens_returns_none(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Covers line 807: when _canonical_leaf_tokens returns empty/falsy, return None.
    monkeypatch.setattr(idemp_mod, "_canonical_leaf_tokens", lambda _leaves: frozenset())

    ledger = {
        "1": {
            "action_type": "archive_file",
            "arguments": {"file_code": "FILE-88"},
            "status": ActionStatus.COMPLETED,
        }
    }
    result = _resolve_via_ledger(
        "archive_file",
        {"file_code": "FILE-88"},
        volatile=(),
        ledger=ledger,
    )
    assert result is None


def test_valid_ledger_match_returns_expected_hash() -> None:
    ledger = {
        "1": {
            "action_type": "archive_file",
            "arguments": {"file_code": "FILE-88"},
            "status": ActionStatus.COMPLETED,
        }
    }
    result = _resolve_via_ledger(
        "archive_file",
        {"file_code": "FILE-88"},
        volatile=(),
        ledger=ledger,
    )
    assert result == stable_hash({"type": "archive_file", "tokens": ["FILE-88"]})
