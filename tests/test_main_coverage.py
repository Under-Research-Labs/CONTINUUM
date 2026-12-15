"""Targeted coverage tests for continuum.cli.main.cmd_daemon (issue #2431)."""

from __future__ import annotations

import argparse
import io
from pathlib import Path
from types import SimpleNamespace

import pytest

from continuum.cli.main import ExitCode, cmd_daemon
from continuum.gateway import GatewayConfigError
from continuum.models import Run
from continuum.storage import SQLiteStorage


def _daemon_args(**overrides: object) -> argparse.Namespace:
    base: dict[str, object] = {
        "config": None,
        "tenant": None,
        "run_id": None,
        "db": None,
        "host": "127.0.0.1",
        "port": 0,
        "tls_cert": None,
        "tls_key": None,
        "pid_file": None,
        "detach": False,
        "status": False,
        "stop": False,
        "watch": False,
        "interval": 1.0,
        "plain": False,
        "json": False,
    }
    base.update(overrides)
    return argparse.Namespace(**base)


def test_cmd_daemon_rejects_gateway_config_error_and_empty_routes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def raise_cfg(_path: Path) -> object:
        raise GatewayConfigError("invalid gateway config")

    monkeypatch.setattr("continuum.gateway.load_gateway_config", raise_cfg)
    out, err = io.StringIO(), io.StringIO()
    assert cmd_daemon(_daemon_args(), None, out, err) == ExitCode.ERROR  # type: ignore[arg-type]
    assert "error: invalid gateway config" in err.getvalue()

    monkeypatch.setattr("continuum.gateway.load_gateway_config", lambda _p: {})
    out2, err2 = io.StringIO(), io.StringIO()
    assert cmd_daemon(_daemon_args(), None, out2, err2) == ExitCode.ERROR  # type: ignore[arg-type]
    assert "no upstreams registered" in err2.getvalue()


def test_cmd_daemon_resolves_active_run_from_storage(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db = str(tmp_path / "daemon_active.db")
    with SQLiteStorage(db) as store:
        store.create_run_started(Run(run_id="run_daemon_1", goal="Daemon goal"))

        monkeypatch.setattr(
            "continuum.gateway.load_gateway_config",
            lambda _p: {"upstreams": {"mock": {}}},
        )
        monkeypatch.setattr("continuum.gateway.load_gateway_tenant", lambda _p: None)

        seen: dict[str, object] = {}

        class FakeServer:
            def __init__(
                self, _factory: object, run_id: str | None, _routes: object, **_kwargs: object
            ) -> None:
                seen["run_id"] = run_id
                seen.update(_kwargs)
                self.port = 8765
                self.server_address = ("127.0.0.1", 8765)

            def serve_forever(self) -> None:
                raise KeyboardInterrupt

            def shutdown(self) -> None:
                seen["closed"] = True

        monkeypatch.setattr("continuum.gateway.GatewayServer", FakeServer)
        out, err = io.StringIO(), io.StringIO()
        code = cmd_daemon(_daemon_args(pid_file=str(tmp_path / "daemon.pid")), store, out, err)

    assert code == ExitCode.OK
    assert seen["run_id"] == "run_daemon_1"
    assert seen["closed"] is True
