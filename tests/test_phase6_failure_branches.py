"""Failure paths of the Phase 6 adapter-failure and concurrent-recovery scenarios (#2745).

The scenarios pass on a healthy library, so their ``ctx.fail`` guards and most of
the failing adapter's methods never run there. These tests break the behaviour
each guard watches and check that the scenario reports it.
"""

from __future__ import annotations

from typing import Any

import pytest

from continuum.benchmark.phase6 import RecoveryOutcome, run_scenario, scenarios


@pytest.mark.parametrize("method", ["capture_state", "restore_state", "intercept_action"])
def test_failing_adapter_raises_from_every_capability(
    method: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    factories: list[Any] = []
    register = scenarios.register_adapter

    def capture(name: str, factory: Any) -> None:
        factories.append(factory)
        register(name, factory)

    monkeypatch.setattr(scenarios, "register_adapter", capture)
    run_scenario("adapter_failure", scenarios.scenario_adapter_failure_across_environments)
    adapter = factories[0]()(storage=object())

    with pytest.raises(NotImplementedError):
        getattr(adapter, method)()


def test_swallowed_adapter_failure_is_reported(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(scenarios, "recover", lambda *args, **kwargs: None)

    result = run_scenario("adapter_failure", scenarios.scenario_adapter_failure_across_environments)

    assert result.outcome is RecoveryOutcome.FAIL
    assert "FAIL: adapter failure was swallowed instead of surfaced" in result.notes


def test_append_while_lease_is_held_is_reported(monkeypatch: pytest.MonkeyPatch) -> None:
    class UnlockedLedger:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            self._entries: list[Any] = []

        def append_decision(self, run_id: str, contract: Any) -> None:
            self._entries.append(contract)

        def entries(self, run_id: str) -> list[Any]:
            return self._entries

    monkeypatch.setattr(scenarios, "RecoveryLedger", UnlockedLedger)

    result = run_scenario("concurrent_recovery", scenarios.scenario_concurrent_recovery_safety)

    assert result.outcome is RecoveryOutcome.FAIL
    assert "FAIL: second holder appended while the lease was held" in result.notes
