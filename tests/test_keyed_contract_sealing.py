"""Tests for keyed contract sealing, fail-closed verification, and rotation (#2676)."""

from __future__ import annotations

import pytest

from continuum.models import RecoveryContract, RecoverySafety
from continuum.recovery.contract import (
    contract_digest,
    seal_contract,
    verify_contract,
    verify_contract_detailed,
)


def _base_contract() -> RecoveryContract:
    return RecoveryContract(
        run_id="run_1",
        checkpoint_version=3,
        recovery_status=RecoverySafety.SAFE_TO_RESUME,
        reason="all checks passed",
    )


def test_keyed_seal_verifies_with_matching_key_and_rejects_tampering() -> None:
    keys = {"k1": b"secret-key-1"}
    sealed = seal_contract(_base_contract(), key_id="k1", key=keys["k1"])
    assert sealed.seal_key_id == "k1"
    assert sealed.integrity_hash is not None
    assert verify_contract(sealed, keys=keys) is True

    tampered = sealed.model_copy(update={"reason": "tampered"})
    detail = verify_contract_detailed(tampered, keys=keys)
    assert detail.verified is False
    assert "mismatch" in detail.reason


def test_keyed_contract_never_falls_back_to_plain_hash() -> None:
    keys = {"k1": b"secret-key-1"}
    sealed = seal_contract(_base_contract(), key_id="k1", key=keys["k1"])

    # Replace integrity_hash with a recomputed unkeyed plain hash.
    downgraded = sealed.model_copy(
        update={"integrity_hash": contract_digest(sealed, sealed.contract_version)}
    )
    assert verify_contract(downgraded, keys=keys) is False
    assert verify_contract(downgraded, keys=None) is False


def test_require_keyed_rejects_unkeyed_contracts_while_default_allows_legacy() -> None:
    legacy = seal_contract(_base_contract())
    assert legacy.seal_key_id is None
    assert verify_contract(legacy) is True

    detail = verify_contract_detailed(legacy, require_keyed=True)
    assert detail.verified is False
    assert "keyed seal required" in detail.reason


def test_key_rotation_grace_and_revocation() -> None:
    old_key = b"old-secret"
    new_key = b"new-secret"
    old_contract = seal_contract(_base_contract(), key_id="k1", key=old_key)
    new_contract = seal_contract(_base_contract(), key_id="k2", key=new_key)

    # During rotation grace: both keys present.
    grace_ring = {"k1": old_key, "k2": new_key}
    assert verify_contract(old_contract, keys=grace_ring) is True
    assert verify_contract(new_contract, keys=grace_ring) is True

    # After retiring k1: old_contract is revoked, new_contract still verifies.
    active_ring = {"k2": new_key}
    assert verify_contract(old_contract, keys=active_ring) is False
    assert verify_contract(new_contract, keys=active_ring) is True


def test_invalid_key_id_and_key_combinations_raise() -> None:
    c = _base_contract()
    with pytest.raises(ValueError, match="key_id"):
        seal_contract(c, key=b"secret")
    with pytest.raises(ValueError, match="key_id"):
        seal_contract(c, key_id="   ", key=b"secret")
    with pytest.raises(ValueError, match="key"):
        seal_contract(c, key_id="k1")
    with pytest.raises(ValueError, match="key"):
        seal_contract(c, key_id="k1", key=b"")
