"""Branch coverage for load_budgets (issue #2338).

`src/continuum/budgets.py` sits at 97.8% coverage; the two untested lines in
`load_budgets` are the guards that refuse a registry that is not a JSON
object, and an `action_types` section that is not an object. These tests pin
both refusal arms plus the success and boundary paths around them. Tests only:
no `src/` behaviour change.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from continuum.budgets import BudgetConfigError, load_budgets


def test_absent_registry_returns_empty_dict(tmp_path: Path) -> None:
    """A missing registry file is an empty registry, not an error."""
    assert load_budgets(tmp_path / "budgets.json") == {}


@pytest.mark.parametrize("raw", [[1, 2], "budgets", 3, True, None])
def test_non_object_json_is_refused(tmp_path: Path, raw: Any) -> None:
    """A registry that is not a JSON object is refused (line 162)."""
    path = tmp_path / "budgets.json"
    path.write_text(json.dumps(raw), encoding="utf-8")
    with pytest.raises(BudgetConfigError, match="expected a JSON object"):
        load_budgets(path)


@pytest.mark.parametrize("bad", ["send_invoice", ["send_invoice"], 3])
def test_non_object_action_types_is_refused(tmp_path: Path, bad: Any) -> None:
    """An `action_types` section that is not an object is refused (line 165)."""
    path = tmp_path / "budgets.json"
    path.write_text(json.dumps({"action_types": bad}), encoding="utf-8")
    with pytest.raises(BudgetConfigError, match="'action_types' must be an object"):
        load_budgets(path)


def test_valid_registry_returns_raw(tmp_path: Path) -> None:
    """A well-formed registry loads unchanged."""
    raw = {
        "action_types": {"send_invoice": {"max_attempts": 3}},
        "default_max_attempts": 2,
    }
    path = tmp_path / "budgets.json"
    path.write_text(json.dumps(raw), encoding="utf-8")
    assert load_budgets(path) == raw


def test_empty_object_registry_is_accepted(tmp_path: Path) -> None:
    """An empty object is a valid, empty registry."""
    path = tmp_path / "budgets.json"
    path.write_text("{}", encoding="utf-8")
    assert load_budgets(path) == {}
