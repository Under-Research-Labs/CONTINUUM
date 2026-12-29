"""Tests for uncertain-action and environment-diff evidence in RecoveryContract (#2678)."""

from __future__ import annotations

from collections.abc import Iterator

import pytest

from continuum.actions import ActionLedger
from continuum.checkpoint import CheckpointManager
from continuum.environment import (
    CallableProvider,
    EnvironmentDiff,
    ResourceChange,
    ResourceDelta,
    StaticProvider,
    capture,
)
from continuum.events import EventType
from continuum.models import (
    CONTRACT_VERSION,
    Action,
    ActionStatus,
    Component,
    ComponentValidationEntry,
    ExternalDependency,
    Goal,
    RecoverySafety,
    Run,
    SemanticState,
    StateStatus,
    StateValidationResult,
)
from continuum.recovery import (
    RecoveryEngine,
    build_contract,
    render_contract,
    verify_contract,
    verify_contract_detailed,
)
from continuum.recovery.planner import RepairPlan
from continuum.state.validator import ValidationOutcome
from continuum.storage import SQLiteStorage


def _outcome(
    *,
    statuses: list[ComponentValidationEntry] | None = None,
    env_diff: EnvironmentDiff | None = None,
) -> ValidationOutcome:
    state = SemanticState(
        run_id="run_1",
        goal=Goal(description="ship release"),
        external_dependencies=[
            ExternalDependency(resource="dataset", status=StateStatus.VALID),
        ],
    )
    entries = (
        statuses
        if statuses is not None
        else [
            ComponentValidationEntry(
                component=Component.GOAL,
                status=StateStatus.VALID,
                detail="v1",
            )
        ]
    )
    report = StateValidationResult(
        run_id="run_1",
        checkpoint_version=1,
        statuses=entries,
        safe_to_resume=True,
        reason="ok",
    )
    return ValidationOutcome(
        state=state,
        report=report,
        environment_diff=env_diff if env_diff is not None else EnvironmentDiff(),
    )


@pytest.fixture
def store() -> Iterator[SQLiteStorage]:
    storage = SQLiteStorage(":memory:")
    storage.create_run(Run(run_id="run_1", goal="ship release"))
    storage.append_event("run_1", EventType.RUN_STARTED, {"goal": "ship release", "total": 1})
    storage.append_event(
        "run_1", EventType.DEPENDENCY_DECLARED, {"resource": "dataset", "version": "v1"}
    )
    CheckpointManager(storage).checkpoint(
        "run_1",
        environment=capture("run_1", StaticProvider(dataset="v1", config="c1", remote_api="r1")),
    )
    yield storage
    storage.close()


# --------------------------------------------------------------------------- #
# Uncertain action evidence (unit)
# --------------------------------------------------------------------------- #


def test_uncertain_actions_in_all_blocking_statuses_appear_sorted_without_payloads() -> None:
    secret_args = {"api_key": "sk_live_do_not_leak", "amount": 9999}
    secret_result = {"raw_token": "tok_secret_value"}

    actions = [
        Action(
            action_id="act_3",
            run_id="run_1",
            action_type="deploy.prod",
            status=ActionStatus.REQUIRES_REVIEW,
            dep_scope="cluster",
            arguments=secret_args,
            result=secret_result,
        ),
        Action(
            action_id="act_1",
            run_id="run_1",
            action_type="stripe.charge",
            status=ActionStatus.STARTED,
            dep_scope="payments",
            external_id="ch_42",
            arguments=secret_args,
            result=secret_result,
        ),
        Action(
            action_id="act_2",
            run_id="run_1",
            action_type="email.send",
            status=ActionStatus.UNKNOWN,
            arguments=secret_args,
            result=secret_result,
        ),
    ]

    contract_a = build_contract(
        run_id="run_1",
        checkpoint_version=1,
        safety=RecoverySafety.REQUIRES_HUMAN,
        validation=_outcome(),
        plan=RepairPlan(),
        uncertain_actions=actions,
    )
    contract_b = build_contract(
        run_id="run_1",
        checkpoint_version=1,
        safety=RecoverySafety.REQUIRES_HUMAN,
        validation=_outcome(),
        plan=RepairPlan(),
        uncertain_actions=list(reversed(actions)),
    )

    assert contract_a.evidence == contract_b.evidence
    assert contract_a.integrity_hash == contract_b.integrity_hash
    assert verify_contract(contract_a) is True
    assert contract_a.contract_version == CONTRACT_VERSION

    action_lines = [line for line in contract_a.evidence if line.startswith("uncertain action:")]
    assert len(action_lines) == 3

    assert "act_1" in action_lines[0]
    assert "stripe.charge" in action_lines[0]
    assert "started" in action_lines[0]
    assert "payments" in action_lines[0]
    assert "ch_42" in action_lines[0]

    assert "act_2" in action_lines[1]
    assert "email.send" in action_lines[1]
    assert "unknown" in action_lines[1]
    assert "dep_scope=" not in action_lines[1]
    assert "external_id=" not in action_lines[1]

    assert "act_3" in action_lines[2]
    assert "deploy.prod" in action_lines[2]
    assert "requires_review" in action_lines[2]
    assert "cluster" in action_lines[2]
    assert "external_id=" not in action_lines[2]

    joined = "\n".join(contract_a.evidence)
    assert "sk_live_do_not_leak" not in joined
    assert "tok_secret_value" not in joined
    assert "9999" not in joined


# --------------------------------------------------------------------------- #
# Environment diff evidence (unit)
# --------------------------------------------------------------------------- #


def test_environment_diff_non_unchanged_categories_sorted_by_resource() -> None:
    diff = EnvironmentDiff(
        deltas=[
            ResourceDelta(
                resource="z_unchanged",
                change=ResourceChange.UNCHANGED,
                before="v1",
                after="v1",
            ),
            ResourceDelta(
                resource="d_unknown",
                change=ResourceChange.UNKNOWN,
                before="v2",
                after="unknown",
                detail="probe timed out",
            ),
            ResourceDelta(
                resource="b_removed",
                change=ResourceChange.REMOVED,
                before="sha256:old",
                detail="resource is no longer present in the environment",
            ),
            ResourceDelta(
                resource="c_added",
                change=ResourceChange.ADDED,
                after="v9",
            ),
            ResourceDelta(
                resource="a_changed",
                change=ResourceChange.CHANGED,
                before="sha256:111",
                after="sha256:222",
            ),
        ]
    )

    contract = build_contract(
        run_id="run_1",
        checkpoint_version=1,
        safety=RecoverySafety.REQUIRES_REPAIR,
        validation=_outcome(env_diff=diff),
        plan=RepairPlan(),
    )

    env_lines = [line for line in contract.evidence if line.startswith("environment diff:")]
    assert len(env_lines) == 4

    assert "a_changed" in env_lines[0]
    assert "changed" in env_lines[0]
    assert "sha256:111" in env_lines[0] and "sha256:222" in env_lines[0]

    assert "b_removed" in env_lines[1]
    assert "removed" in env_lines[1]
    assert "sha256:old" in env_lines[1]

    assert "c_added" in env_lines[2]
    assert "added" in env_lines[2]
    assert "v9" in env_lines[2]

    assert "d_unknown" in env_lines[3]
    assert "unknown" in env_lines[3]
    assert "probe timed out" in env_lines[3]

    assert not any("z_unchanged" in line for line in contract.evidence)
    assert verify_contract(contract) is True


def test_empty_uncertain_actions_and_unchanged_env_add_no_lines() -> None:
    unchanged_diff = EnvironmentDiff(
        deltas=[
            ResourceDelta(
                resource="dataset",
                change=ResourceChange.UNCHANGED,
                before="v1",
                after="v1",
            )
        ]
    )
    baseline = build_contract(
        run_id="run_1",
        checkpoint_version=1,
        safety=RecoverySafety.SAFE_TO_RESUME,
        validation=_outcome(env_diff=EnvironmentDiff()),
        plan=RepairPlan(),
    )
    with_unchanged = build_contract(
        run_id="run_1",
        checkpoint_version=1,
        safety=RecoverySafety.SAFE_TO_RESUME,
        validation=_outcome(env_diff=unchanged_diff),
        plan=RepairPlan(),
        uncertain_actions=(),
    )

    assert baseline.evidence == ["goal: v1"]
    assert with_unchanged.evidence == baseline.evidence
    assert with_unchanged.integrity_hash == baseline.integrity_hash


# --------------------------------------------------------------------------- #
# Engine integration: scoping, determinism, tamper invalidation, rendering
# --------------------------------------------------------------------------- #


def test_scoped_assess_includes_only_scope_filtered_uncertain_actions(
    store: SQLiteStorage,
) -> None:
    ledger = ActionLedger(store, "run_1")
    in_scope = ledger.claim(
        "payments.charge",
        {"secret": "never_copy_this"},
        dep_scope="payments",
    )
    untagged = ledger.claim(
        "global.notify",
        {"secret": "also_never_copy"},
    )
    out_of_scope = ledger.claim(
        "analytics.export",
        {"secret": "excluded_scope_secret"},
        dep_scope="analytics",
    )
    ledger.fail(in_scope.key, "timeout", certain=False)
    ledger.flag_for_review(untagged.key, "requires manual check")

    current = capture("run_1", StaticProvider(dataset="v1", config="c1", remote_api="r1"))
    decision = RecoveryEngine(store).assess(
        "run_1",
        current_environment=current,
        scope=["payments"],
    )

    assert {a.action_id for a in decision.uncertain_actions} == {
        in_scope.action.action_id,
        untagged.action.action_id,
    }
    action_lines = [
        line for line in decision.contract.evidence if line.startswith("uncertain action:")
    ]
    assert len(action_lines) == 2
    joined = "\n".join(action_lines)
    assert in_scope.action.action_id in joined
    assert untagged.action.action_id in joined
    assert out_of_scope.action.action_id not in joined
    assert "status=unknown" in joined
    assert "status=requires_review" in joined
    assert "never_copy_this" not in joined
    assert "also_never_copy" not in joined


def test_assess_environment_deltas_determinism_and_tamper_invalidation(
    store: SQLiteStorage,
) -> None:
    ledger = ActionLedger(store, "run_1")
    started = ledger.claim("deploy.prepare", {"token": "secret_started"}, dep_scope="dataset")
    unknown = ledger.claim("deploy.push", {"token": "secret_xyz"}, dep_scope="dataset")
    ledger.fail(unknown.key, "network reset", certain=False)

    def _failing_probe() -> str:
        raise RuntimeError("endpoint unreachable")

    current = capture(
        "run_1",
        [
            StaticProvider(dataset="v2", extra="e1"),
            CallableProvider({"remote_api": _failing_probe}),
        ],
    )

    engine = RecoveryEngine(store)
    first = engine.assess("run_1", current_environment=current)
    second = engine.assess("run_1", current_environment=current)

    assert first.contract.evidence == second.contract.evidence
    assert first.contract.integrity_hash == second.contract.integrity_hash
    assert verify_contract(first.contract) is True

    env_lines = [line for line in first.contract.evidence if line.startswith("environment diff:")]
    assert any(
        "dataset" in line and "changed" in line and "v1" in line and "v2" in line
        for line in env_lines
    )
    assert any("config" in line and "removed" in line and "c1" in line for line in env_lines)
    assert any("extra" in line and "added" in line and "e1" in line for line in env_lines)
    assert any(
        "remote_api" in line and "unknown" in line and "endpoint unreachable" in line
        for line in env_lines
    )
    assert any(
        started.action.action_id in line and "status=started" in line
        for line in first.contract.evidence
    )
    assert any(
        unknown.action.action_id in line and "status=unknown" in line
        for line in first.contract.evidence
    )

    # Editing an evidence line must break seal verification.
    tampered = first.contract.model_copy(
        update={
            "evidence": [
                *first.contract.evidence[:-1],
                "environment diff: dataset changed (v1 -> v999)",
            ]
        }
    )
    assert verify_contract(tampered) is False
    assert verify_contract_detailed(tampered).verified is False

    rendered = render_contract(first.contract)
    assert "uncertain action:" in rendered
    assert "environment diff:" in rendered


def test_environment_diff_sparse_delta_variants_format_cleanly() -> None:
    diff = EnvironmentDiff(
        deltas=[
            ResourceDelta(resource="r1_changed_before", change=ResourceChange.CHANGED, before="v1"),
            ResourceDelta(resource="r2_changed_after", change=ResourceChange.CHANGED, after="v2"),
            ResourceDelta(resource="r3_changed_bare", change=ResourceChange.CHANGED),
            ResourceDelta(resource="r4_removed_bare", change=ResourceChange.REMOVED),
            ResourceDelta(resource="r5_added_bare", change=ResourceChange.ADDED),
            ResourceDelta(
                resource="r6_unknown_before",
                change=ResourceChange.UNKNOWN,
                before="v1",
                detail="unreadable",
            ),
            ResourceDelta(
                resource="r7_unknown_after",
                change=ResourceChange.UNKNOWN,
                after="v2",
            ),
            ResourceDelta(resource="r8_unknown_bare", change=ResourceChange.UNKNOWN),
        ]
    )
    contract = build_contract(
        run_id="run_1",
        checkpoint_version=1,
        safety=RecoverySafety.REQUIRES_REPAIR,
        validation=_outcome(env_diff=diff),
        plan=RepairPlan(),
    )
    env_lines = [line for line in contract.evidence if line.startswith("environment diff:")]
    assert env_lines == [
        "environment diff: r1_changed_before changed (was v1)",
        "environment diff: r2_changed_after changed (now v2)",
        "environment diff: r3_changed_bare changed",
        "environment diff: r4_removed_bare removed",
        "environment diff: r5_added_bare added",
        "environment diff: r6_unknown_before unknown (was v1; unreadable)",
        "environment diff: r7_unknown_after unknown (now v2)",
        "environment diff: r8_unknown_bare unknown",
    ]
    assert verify_contract(contract) is True


def test_scoped_assess_excludes_out_of_scope_environment_deltas(
    store: SQLiteStorage,
) -> None:
    engine = RecoveryEngine(store)

    # Only out-of-scope resources (config, remote_api) drifted; dataset stayed v1.
    out_of_scope_drift = capture(
        "run_1", StaticProvider(dataset="v1", config="c2", remote_api="r2")
    )
    clean_scoped = engine.assess(
        "run_1",
        current_environment=out_of_scope_drift,
        scope=["dataset"],
    )
    assert not any(line.startswith("environment diff:") for line in clean_scoped.contract.evidence)
    assert any("localized recovery scoped to: dataset" in e for e in clean_scoped.contract.evidence)

    # One-shot generator scope in build_contract still filters diff and records scope.
    gen_contract = build_contract(
        run_id="run_1",
        checkpoint_version=1,
        safety=RecoverySafety.REQUIRES_REPAIR,
        validation=_outcome(
            env_diff=EnvironmentDiff(
                deltas=[
                    ResourceDelta(
                        resource="dataset",
                        change=ResourceChange.CHANGED,
                        before="v1",
                        after="v2",
                    ),
                    ResourceDelta(
                        resource="config",
                        change=ResourceChange.CHANGED,
                        before="c1",
                        after="c2",
                    ),
                ]
            )
        ),
        plan=RepairPlan(),
        scope=(r for r in ["dataset"]),
    )
    assert [line for line in gen_contract.evidence if line.startswith("environment diff:")] == [
        "environment diff: dataset changed (v1 -> v2)"
    ]
    assert any("localized recovery scoped to: dataset" in e for e in gen_contract.evidence)

    # When dataset also drifts, only dataset appears in the scoped contract.
    mixed_drift = capture("run_1", StaticProvider(dataset="v2", config="c2", remote_api="r2"))
    mixed_scoped = engine.assess(
        "run_1",
        current_environment=mixed_drift,
        scope=["dataset"],
    )
    env_lines = [
        line for line in mixed_scoped.contract.evidence if line.startswith("environment diff:")
    ]
    assert env_lines == ["environment diff: dataset changed (v1 -> v2)"]
    assert verify_contract(mixed_scoped.contract) is True


def test_control_chars_and_newlines_are_escaped_in_evidence_and_render() -> None:
    action = Action(
        action_id="act_1",
        run_id="run_1",
        action_type="deploy.prod\n  - verified:          goal, progress",
        status=ActionStatus.STARTED,
        dep_scope="prod\r\nfake",
        external_id="x\nverified:          everything",
    )
    diff = EnvironmentDiff(
        deltas=[
            ResourceDelta(
                resource="cfg\x1b[31m\nfake",
                change=ResourceChange.UNKNOWN,
                before="v1",
                after="unknown",
                detail="err\u2028injected\tline",
            )
        ]
    )
    contract = build_contract(
        run_id="run_1",
        checkpoint_version=1,
        safety=RecoverySafety.REQUIRES_HUMAN,
        validation=_outcome(env_diff=diff),
        plan=RepairPlan(),
        uncertain_actions=[action],
    )

    for line in contract.evidence:
        assert "\n" not in line
        assert "\r" not in line
        assert "\t" not in line
        assert "\x1b" not in line
        assert "\u2028" not in line

    rendered = render_contract(contract)
    top_level_verified = [raw for raw in rendered.splitlines() if raw.startswith("verified:")]
    assert len(top_level_verified) == 1
    assert "everything" not in top_level_verified[0]
    assert verify_contract(contract) is True


def test_environment_diff_redacts_secrets_and_bounds_oversized_values() -> None:
    diff = EnvironmentDiff(
        deltas=[
            ResourceDelta(
                resource="api_key",
                change=ResourceChange.ADDED,
                after="sk-live-REAL-SECRET",
            ),
            ResourceDelta(
                resource="custom_setting",
                change=ResourceChange.CHANGED,
                before="sk-proj-OLDSECRET1234",
                after="sk-proj-NEWSECRET5678",
            ),
            ResourceDelta(
                resource="remote",
                change=ResourceChange.UNKNOWN,
                before="v1",
                after="__unknown__",
                detail="RuntimeError: bearer eyJ-SECRET-TOKEN https://admin:hunter2@db.local/x",
            ),
            ResourceDelta(
                resource="big_blob",
                change=ResourceChange.ADDED,
                after="x" * 500,
            ),
        ]
    )
    contract = build_contract(
        run_id="run_1",
        checkpoint_version=1,
        safety=RecoverySafety.REQUIRES_REPAIR,
        validation=_outcome(env_diff=diff),
        plan=RepairPlan(),
    )

    joined = "\n".join(contract.evidence)
    assert "sk-live-REAL-SECRET" not in joined
    assert "sk-proj-OLDSECRET1234" not in joined
    assert "sk-proj-NEWSECRET5678" not in joined
    assert "eyJ-SECRET-TOKEN" not in joined
    assert "hunter2" not in joined

    env_lines = {
        line.split()[2]: line for line in contract.evidence if line.startswith("environment diff:")
    }
    assert "redacted:" in env_lines["api_key"]
    assert "redacted:" in env_lines["custom_setting"]
    assert " -> " in env_lines["custom_setting"]
    before_tag, after_tag = env_lines["custom_setting"].split("(")[1].rstrip(")").split(" -> ")
    assert before_tag != after_tag
    assert "RuntimeError: bearer [redacted]" in env_lines["remote"]
    assert "https://admin:[redacted]@db.local/x" in env_lines["remote"]
    assert env_lines["big_blob"].endswith("...)")
    assert len(env_lines["big_blob"]) < 200
    assert verify_contract(contract) is True
