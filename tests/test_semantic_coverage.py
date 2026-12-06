"""Pin the provenance stamp's arms in ``semantic.py`` (#2247).

``_provenance`` decides which origin a projected component inherits. A
stamped ``derived_origin`` string is parsed as an ``Origin``; a stamp that
is not a known origin degrades to ``EXTERNAL_AGENT`` so a derived artifact
never amplifies a weak source; and a missing or non-string stamp falls
back to the event's own ``source``. The provenance record must also carry
the event's sequence, id and the deterministic extractor, whatever origin
was chosen.
"""

from __future__ import annotations

from continuum.events import Event, EventType
from continuum.models import Origin
from continuum.state.semantic import _provenance


def _event(*, payload: dict[str, object], source: Origin = Origin.HUMAN) -> Event:
    return Event(
        run_id="run_1",
        sequence=7,
        type=EventType.FINDING_ADDED,
        payload=payload,
        source=source,
    )


def test_a_valid_stamp_is_parsed_as_that_origin() -> None:
    provenance = _provenance(_event(payload={"derived_origin": "human"}))
    assert provenance.origin is Origin.HUMAN


def test_an_unknown_stamp_degrades_to_external_agent() -> None:
    provenance = _provenance(_event(payload={"derived_origin": "not-an-origin"}))
    assert provenance.origin is Origin.EXTERNAL_AGENT


def test_a_non_string_stamp_falls_back_to_the_event_source() -> None:
    for stamp in (42, {"origin": "human"}, ["human"]):
        provenance = _provenance(_event(payload={"derived_origin": stamp}))
        assert provenance.origin is Origin.HUMAN, (
            f"stamp {stamp!r} did not fall back to event.source"
        )


def test_a_missing_stamp_falls_back_to_the_event_source() -> None:
    provenance = _provenance(_event(payload={}))
    assert provenance.origin is Origin.HUMAN


def test_the_provenance_carries_the_event_identity_and_extractor() -> None:
    event = _event(payload={"derived_origin": "llm"})
    provenance = _provenance(event)
    assert provenance.source_sequence == event.sequence
    assert provenance.source_event_id == event.event_id
    assert provenance.extractor == "deterministic"
