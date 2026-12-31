# Recovery

The recovery engine decides how, and whether, a run may resume. It combines the
validator's environment check, the action ledger's uncertain outcomes, and the
checkpoint state into a single `RecoveryDecision`.

```python
from continuum.recovery.engine import RecoveryEngine

engine = RecoveryEngine(storage)
decision = engine.assess(run_id, current_environment=env)
print(
    decision.mode
)  # RESUME | REPAIR_AND_RESUME | ROLLBACK | WAIT | REQUEST_HUMAN | REPLAN | ABORT
if decision.permits("resume"):
    ...
```

## RecoveryEngine

`continuum.recovery.engine.RecoveryEngine(storage, *, validator=None, strict_unknown=True, validation_rules=None, registry=None)`

### `assess(run_id, *, current_environment=None, expected_model=None, replay=True, validation_rules=None) -> RecoveryDecision`

Decide how `run_id` may resume, without changing anything. `current_environment`
is the live environment to compare against the checkpoint's declared dependencies;
`expected_model` pins the model the run was built for. The engine takes the
maximum on a severity ordering, so the most cautious signal wins regardless of
evaluation order.

`validation_rules` are domain staleness rules ([issue #761](../guides/validation-rules.md)):
they run after built-in validation, over the state it already revised, and their
findings merge by maximum caution, so a rule can escalate a component's status
but can never relax one. Rules are read-only and receive only the state and the
environment. An engine with no rules configured behaves exactly as before, and
a rule that finds nothing leaves the report and the sealed contract unchanged.
Per-assessment rules add to the engine's configured set rather than replacing it.
Nothing is auto-discovered: a rule is executed only because it was handed to the
engine or registered in a `Registry`.

The MCP `continuum_resume` tool and the `continuum resume` CLI accept an
*optional* `run_id`: when omitted they resolve the **active run** via
`Storage.get_active_run()`, the most recently touched run not in a terminal state
(`COMPLETED`/`CRASHED`/`ABORTED`/`FAILED`). That is what lets a fresh session
resume an interrupted run without having remembered its id.

## RecoveryDecision

`continuum.recovery.engine.RecoveryDecision(run_id, mode, contract, plan, validation, restored, uncertain_actions=(), rationale=())`

### `mode`

One of the seven `RecoveryMode` values: `RESUME`, `REPAIR_AND_RESUME`, `ROLLBACK`, `WAIT`, `REQUEST_HUMAN`, `REPLAN`, or `ABORT` (there is no `REPLAY` mode).

### `permits(action) -> bool`

Whether `action` is the single step the contract currently allows. For
`REQUEST_HUMAN` this is typically `confirm`; for `RESUME` it is `resume`.

### `render() -> str`

A human-readable explanation of the decision and its rationale, suitable for
printing or handing to an operator.

### `validation`, `restored`, `uncertain_actions`, `plan`, `contract`, `rationale`

The underlying `ValidationOutcome`, the `RestoredRun`, any actions whose outcome
is unknown, the repair `RepairPlan`, the `RecoveryContract`, and the textual
reasons for the decision.

## Liveness and risk signals

Beyond validation, the engine weighs two live signals. A liveness advisory
from `continuum.recovery.health` reports whether the run has gone quiet past
its cadence contract (`LIVENESS_SILENCE_DETECTED` events in the log, evaluated
by `continuum watch`), and
`triggering_risks` carries any external risks mapped through
`.continuum/risk-policy.json` (`src/continuum/recovery/risk.py`). Both are
advisory: silence and risk inform the verdict without replacing validation,
gate, or ledger evidence. See `src/continuum/recovery/engine.py` for how the
signals combine, and the operator guides `docs/guides/liveness-watch.md` and
`docs/guides/risk-policy.md` for the workflows.

## RecoveryContract

`continuum.models.RecoveryContract` is the machine-readable answer to "what am I
allowed to do now, and why?" It is produced by
`continuum.recovery.contract.build_contract` and sealed with a deterministic
integrity digest. A contract is frozen (`model_config = Frozen`): it is never
mutated after construction, and a returned contract is a new object.

### Fields

| Field | Type | Meaning |
| --- | --- | --- |
| `run_id` | `str` | The run the contract describes. |
| `checkpoint_version` | `int` | Checkpoint version the assessment was built from (default `0`). |
| `contract_version` | `int` | Compatibility version whose digest rules sealed the contract (`0` for legacy payloads predating versioning; excluded from the hash payload because it selects the payload). |
| `recovery_status` | `RecoverySafety` | Overall safety verdict (`BLOCKED`, `UNSAFE`, `REQUIRES_HUMAN`, or safe). |
| `verified` | `list[str]` | Sorted, namespaced components that validated; on a degraded fold each name is qualified with `(through sequence N)`. |
| `invalidated` | `list[str]` | Sorted, namespaced components that failed, with their `StateStatus`; also carries inadmissible commitment details and an explicit `projection (invalid: ...)` entry when folding stopped. |
| `required_actions` | `list[str]` | All repair plan steps, in order, for an auditor. |
| `next_allowed_action` | `str \| None` | The single step `permits()` allows. `None` when `recovery_status` is `BLOCKED` or `UNSAFE`, and under `REQUIRES_HUMAN` unless the first step requires human intervention. |
| `evidence` | `list[str]` | Sorted human-readable lines explaining the decision; see [Evidence sources](#evidence-sources). |
| `reason` | `str` | Top-level rationale, threaded from the validation report when the caller supplies none. |
| `post_checkpoint_observations` | `list[dict[str, Any]]` | File observations made by host hooks after the latest checkpoint, disk-checked at assess time. `changed`/`missing` moves the verdict to `REPAIR_AND_RESUME`; `verified` rows are inert. Newest first, with a `truncated` marker on the last row when the cap bites. |
| `liveness` | `dict[str, Any] \| None` | Advisory from `continuum.recovery.health`: last append age and breach count, informational only. |
| `triggering_risks` | `list[str]` | `RISK_OBSERVED` ids that triggered the decision through `.continuum/risk-policy.json`; advisory only. |
| `created_at` | `datetime` | UTC creation time. |
| `integrity_hash` | `str \| None` | Digest over the contract's published terms, attached by `seal_contract`; `None` means unsealed. |

`evidence` and `reason` are additive, backward-compatible fields: both default
to empty so contracts serialized before they existed still load.

### Evidence sources

`build_contract` assembles `evidence` only from information the engine,
validator, and ledger already produced; nothing is invented. Lines come from:

- **Validator details** — each component's per-component detail, namespaced and
  sorted (`_validation_evidence`).
- **Uncertain actions** — actions whose outcome is unknown, plus their
  identifiers and reasons (`_uncertain_action_evidence`).
- **Non-unchanged environment deltas** — dependency differences from the
  checkpoint, excluding unchanged entries (`_environment_diff_evidence`).
- **Admissibility** — for an inadmissible commitment, a `blocking commitment:`
  line naming the action, chain position, type, consumed inputs and reason;
  matching `action:` entries also appear in `invalidated`.
- **Projection failure** — when the log stops folding, a
  `projection stopped at sequence N` line naming the event type and reason,
  plus `verified` entries qualified with the last-good sequence.
- **Scope** — when recovery is localized, `localized recovery scoped to: ...`
  listing the named dependency resources.
- **Budget notes** — `render_budget(budget)` records which dependency's budget
  the recovery charges and how much remains (following the scope line so a
  run-wide fallback is not mistaken for a named scope), plus any caller-supplied
  `budget_notes`.
- **Risk and liveness sections** — `triggering_risks` and `liveness` carry the
  advisory signals separately; they inform the verdict without replacing
  validation, gate, or ledger evidence.

### Sealing and verification

`seal_contract(contract)` returns a copy with `integrity_hash` set to the digest
of the contract's published terms under `CURRENT_CONTRACT_VERSION`, and
`contract_version` set to that version. `verify_contract(contract)` is the
boolean wrapper over `verify_contract_detailed(contract)`, which reports which
version accepted the digest and a diagnostic reason when it does not.

Verification is backward compatible with legacy payloads:

- An unsealed contract (`integrity_hash is None`) never verifies.
- An unknown `contract_version` fails closed rather than guessing what its hash
  covers.
- Otherwise the declared version is tried first, then older supported versions
  in descending order. A legacy contract that predates a covered field has a
  hash computed without it, so the current-version digest cannot match but the
  older digest does.

To inspect a sealed contract for a run, use `continuum show-contract <run_id>`.
