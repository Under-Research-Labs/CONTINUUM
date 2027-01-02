"""Tests for wiring run leases into SidecarServer, ContinuumMCP, and GatewayServer (#2679)."""

from __future__ import annotations

from pathlib import Path

import pytest

from continuum.actions.ledger import ClaimLockError
from continuum.concurrency.lease import InMemoryLeaseCoordinator, SQLiteLeaseCoordinator
from continuum.events import EventType
from continuum.gateway import GatewayServer
from continuum.mcp.server import ContinuumMCP
from continuum.models import Run
from continuum.serve.server import SidecarServer
from continuum.storage.sqlite import SQLiteStorage


def _seed_run(db: Path, run_id: str = "run_1") -> None:
    storage = SQLiteStorage(str(db))
    storage.create_run(Run(run_id=run_id, goal="lease wiring"))
    storage.append_event(run_id, EventType.RUN_STARTED, {"goal": "lease wiring"})


def test_servers_reject_lease_without_holder_id(tmp_path: Path) -> None:
    db = tmp_path / "continuum.db"
    _seed_run(db)
    lease = InMemoryLeaseCoordinator()

    with pytest.raises(ValueError, match="holder_id"):
        SidecarServer(str(db), lease=lease)
    with pytest.raises(ValueError, match="holder_id"):
        SidecarServer(str(db), lease=lease, holder_id="   ")
    with pytest.raises(ValueError, match="holder_id"):
        ContinuumMCP(str(db), lease=lease)
    with pytest.raises(ValueError, match="holder_id"):
        GatewayServer(lambda: SQLiteStorage(str(db)), "run_1", [], lease=lease)


def test_unleased_construction_remains_backward_compatible(tmp_path: Path) -> None:
    db = tmp_path / "continuum.db"
    _seed_run(db)

    sidecar = SidecarServer(str(db))
    mcp = ContinuumMCP(str(db))
    gw = GatewayServer(lambda: SQLiteStorage(str(db)), "run_1", [])
    try:
        assert sidecar.lease is None
        assert mcp.lease is None
        assert gw._lease is None
    finally:
        sidecar.close()
        mcp.close()


def test_two_sidecars_sharing_sqlite_lease_enforce_exclusivity(tmp_path: Path) -> None:
    db = tmp_path / "continuum.db"
    lease_db = tmp_path / "leases.db"
    _seed_run(db)

    lease_a = SQLiteLeaseCoordinator(url=str(lease_db))
    lease_b = SQLiteLeaseCoordinator(url=str(lease_db))
    sidecar_a = SidecarServer(str(db), lease=lease_a, holder_id="worker-a")
    sidecar_b = SidecarServer(str(db), lease=lease_b, holder_id="worker-b")
    try:
        assert lease_a.acquire("run_1", "worker-a") is True
        ledger_a = sidecar_a._ledger("run_1")
        ledger_b = sidecar_b._ledger("run_1")

        # Holder A can claim; Holder B is refused with ClaimLockError.
        claim = ledger_a.claim("send_email", {"to": "a@example.com"})
        assert claim.key

        with pytest.raises(ClaimLockError):
            ledger_b.claim("send_email", {"to": "b@example.com"})

        # Only one ACTION_RECORDED event was appended.
        events = sidecar_a.storage.read_events("run_1")
        action_events = [e for e in events if e.type is EventType.ACTION_RECORDED]
        assert len(action_events) == 1
    finally:
        sidecar_a.close()
        sidecar_b.close()


def test_mcp_propagates_lease_and_holder_id_and_closes(tmp_path: Path) -> None:
    db = tmp_path / "continuum.db"
    lease_db = tmp_path / "leases.db"
    _seed_run(db)

    lease = SQLiteLeaseCoordinator(url=str(lease_db))
    mcp = ContinuumMCP(str(db), lease=lease, holder_id="mcp-1")
    ledger = mcp.ledger("run_1")
    assert ledger._lease is lease
    assert ledger._holder_id == "mcp-1"
    mcp.close()
