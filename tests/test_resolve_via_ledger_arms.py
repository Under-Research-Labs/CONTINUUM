from __future__ import annotations

import sys
from types import ModuleType, SimpleNamespace

import pytest

from continuum.actions import idempotency as idemp_mod
from continuum.actions.idempotency import _resolve_via_ledger
from continuum.models import ActionStatus
from continuum.security.hashing import stable_hash


def test_action_status_import_error_returns_none(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(idemp_mod, "ActionStatus", None, raising=False)

    broken_models = ModuleType("continuum.models")
    monkeypatch.setitem(sys.modules, "continuum.models", broken_models)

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
    ledger = SimpleNamespace(
        run_id="RUN-500",
        _replay=lambda: {
            "1": {
                "action_type": "sync_record",
                "arguments": {"record_id": "INV-9"},
                "status": ActionStatus.COMPLETED,
            }
        },
    )
    calls = 0

    def fake_leaf_tokens(tokens: object) -> frozenset[str]:
    # Let run-id plumbing tokens stay distinct while keeping incoming tokens
    # present until the final anchored-leaves extraction step.
    if isinstance(tokens, dict):
        if "run_id" in tokens and set(tokens.keys()) == {"run_id"}:
            return frozenset({"RUN-500"})
        if tokens.get("request_id") == "REQ-2":
            return frozenset()
        return frozenset({"INV-9"})
    if tokens == "RUN-500":
        return frozenset({"RUN-500"})
    return frozenset({"INV-9"})

    monkeypatch.setattr(idemp_mod, "leaf_tokens", fake_leaf_tokens)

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
    monkeypatch.setattr(
        idemp_mod,
        "_canonical_leaf_tokens",
        lambda _leaves: frozenset(),
    )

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


def test_resolve_via_ledger_returns_expected_hash_on_match() -> None:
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
