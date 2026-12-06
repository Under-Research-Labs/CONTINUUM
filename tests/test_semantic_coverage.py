"""Coverage pins for the pure semantic provenance helper (issue #2284)."""

from __future__ import annotations

from typing import Any

from continuum.events import Event, EventType
from continuum.models import Origin
from continuum.state.semantic import _provenance_clamped


def _event(derived_origin: Any, source: Origin) -> Event:
    return Event(
        run_id="run_prov",
        sequence=1,
        type=EventType.RUN_STARTED,
        payload={"derived_origin": derived_origin},
        source=source,
    )


def test_provenance_clamped_rejects_unknown_derived_origin_string() -> None:
    """An unparseable derived_origin string degrades to EXTERNAL_AGENT (#2284)."""
    event = _event("not-an-origin", Origin.LLM)
    provenance = _provenance_clamped(event, None)
    assert provenance.origin is Origin.EXTERNAL_AGENT
    assert provenance.source_sequence == event.sequence
    assert provenance.source_event_id == event.event_id
    assert provenance.extractor == "deterministic"


def test_provenance_clamped_valid_derived_origin_clamps_with_source() -> None:
    """A valid derived_origin string is clamped against the writer source."""
    event = _event("human", Origin.DETERMINISTIC)
    provenance = _provenance_clamped(event, None)
    # HUMAN (verified) vs DETERMINISTIC (observed): the weaker observed wins.
    assert provenance.origin is Origin.DETERMINISTIC

    event = _event("deterministic", Origin.HUMAN)
    provenance = _provenance_clamped(event, None)
    # DETERMINISTIC (observed) is weaker than HUMAN (verified).
    assert provenance.origin is Origin.DETERMINISTIC


def test_provenance_clamped_includes_weakest_seen_when_an_origin() -> None:
    """A weakest_seen Origin participates in the clamp; non-Origins are ignored."""
    event = _event("human", Origin.HUMAN)
    provenance = _provenance_clamped(event, Origin.LLM)
    # Without weakest_seen this would be HUMAN; LLM (agent-asserted) drags it down.
    assert provenance.origin is Origin.EXTERNAL_AGENT

    provenance = _provenance_clamped(event, "not-an-origin")
    assert provenance.origin is Origin.HUMAN


def test_provenance_clamped_non_string_claim_uses_event_source() -> None:
    """A non-string derived_origin falls back to the writer's own source."""
    for bad in (None, 42, {"origin": "human"}):
        event = _event(bad, Origin.LLM)
        provenance = _provenance_clamped(event, None)
        assert provenance.origin is Origin.LLM
