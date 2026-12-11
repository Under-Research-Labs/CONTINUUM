"""Targeted coverage tests for ``continuum.actions.idempotency._canonical_leaf_tokens`` (#2372).

``_canonical_leaf_tokens`` collapses derived renderings of an authorization
token so equivalent spellings hash identically: a ``readme.md`` next to a
bare ``readme`` is the same token twice, and so is ``INV-001.sent`` next to
``INV-001``. An empty set has nothing to collapse.
"""

from __future__ import annotations

from continuum.actions import idempotency
from continuum.actions.idempotency import _canonical_leaf_tokens


def test_an_empty_token_set_is_returned_unchanged() -> None:
    """Nothing to collapse: the empty set passes through untouched."""
    assert _canonical_leaf_tokens(frozenset()) == frozenset()


def test_a_derived_rendering_collapses_onto_its_bare_stem() -> None:
    """``readme.md`` beside ``readme`` is the same token twice."""
    assert _canonical_leaf_tokens(frozenset({"readme", "readme.md"})) == frozenset({"readme"})
    assert _canonical_leaf_tokens(frozenset({"INV-001", "INV-001.sent"})) == frozenset({"INV-001"})


def test_an_unknown_suffix_is_not_a_derived_rendering() -> None:
    """A suffix outside the known list keeps both spellings distinct."""
    assert _canonical_leaf_tokens(frozenset({"readme", "readme.xyz"})) == frozenset(
        {"readme", "readme.xyz"}
    )


def test_unrelated_tokens_are_kept() -> None:
    """Tokens that share no stem are all kept."""
    assert _canonical_leaf_tokens(frozenset({"alpha", "beta"})) == frozenset({"alpha", "beta"})


def test_folded_ledger_with_records_refuses_token_fallback(monkeypatch) -> None:
    class Ledger:
        def folded(self):
            return [{"action": "existing"}]

    monkeypatch.setattr(idempotency, "_resolve_via_ledger", lambda *args: None)

    result = idempotency.resolve_authorization_id(
        "test.action",
        arguments={"invoice": "INV-001"},
        ledger=Ledger(),
    )

    assert result is None


def test_all_ledger_with_records_refuses_token_fallback(monkeypatch) -> None:
    class Ledger:
        def all(self):
            return [{"action": "existing"}]

    monkeypatch.setattr(idempotency, "_resolve_via_ledger", lambda *args: None)

    result = idempotency.resolve_authorization_id(
        "test.action",
        arguments={"invoice": "INV-001"},
        ledger=Ledger(),
    )

    assert result is None


def test_ledger_accessor_exception_refuses_token_fallback(monkeypatch) -> None:
    class Ledger:
        def folded(self):
            raise RuntimeError("ledger unavailable")

    monkeypatch.setattr(idempotency, "_resolve_via_ledger", lambda *args: None)

    result = idempotency.resolve_authorization_id(
        "test.action",
        arguments={"invoice": "INV-001"},
        ledger=Ledger(),
    )

    assert result is None


def test_ledger_without_accessor_refuses_token_fallback(monkeypatch) -> None:
    monkeypatch.setattr(idempotency, "_resolve_via_ledger", lambda *args: None)

    result = idempotency.resolve_authorization_id(
        "test.action",
        arguments={"invoice": "INV-001"},
        ledger=object(),
    )

    assert result is None


def test_ledger_resolution_exception_falls_back_to_tokens(monkeypatch) -> None:
    def raise_error(*args):
        raise RuntimeError("ledger resolution failed")

    captured_payloads = []

    def capture_hash(payload):
        captured_payloads.append(payload)
        return "fallback-id"

    monkeypatch.setattr(idempotency, "_resolve_via_ledger", raise_error)
    monkeypatch.setattr(idempotency, "identity_tokens", lambda *args, **kwargs: {"invoice"})
    monkeypatch.setattr(idempotency, "leaf_tokens", lambda tokens: {"invoice"})
    monkeypatch.setattr(idempotency, "_canonical_leaf_tokens", lambda tokens: {"invoice"})
    monkeypatch.setattr(idempotency, "stable_hash", capture_hash)

    result = idempotency.resolve_authorization_id(
        "test.action",
        arguments={"invoice": "INV-001"},
        ledger=object(),
    )

    assert result == "fallback-id"
    assert captured_payloads == [{"type": "test.action", "tokens": ["invoice"]}]


def test_empty_identity_tokens_return_none(monkeypatch) -> None:
    monkeypatch.setattr(idempotency, "identity_tokens", lambda *args, **kwargs: set())

    result = idempotency.resolve_authorization_id(
        "test.action",
        arguments={},
    )

    assert result is None


def test_empty_canonical_tokens_return_none(monkeypatch) -> None:
    monkeypatch.setattr(idempotency, "identity_tokens", lambda *args, **kwargs: {"invoice"})
    monkeypatch.setattr(idempotency, "leaf_tokens", lambda tokens: {"invoice"})
    monkeypatch.setattr(idempotency, "_canonical_leaf_tokens", lambda tokens: set())

    result = idempotency.resolve_authorization_id(
        "test.action",
        arguments={"invoice": "INV-001"},
    )

    assert result is None
