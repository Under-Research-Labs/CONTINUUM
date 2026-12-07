"""Coverage pins for the sidecar HTTP body-read refusal paths (issue #2283)."""

from __future__ import annotations

import io
import json
from collections.abc import Iterator
from typing import Any

import pytest
from continuum.mcp.authz import CONFIRM_ENV_VAR, AuthorizationPolicy
from continuum.mcp.server import build_server
from continuum.serve.server import MAX_SIDECAR_BODY_BYTES, SidecarHTTP, SidecarServer
from tests.mcp_helpers import fake_context as _ctx

TEST_CLIENT = "pytest-client"


class _FakeHeaders:
    """Minimal email-message stand-in: only ``get`` is consulted."""

    def __init__(self, values: dict[str, str]) -> None:
        self._values = values

    def get(self, key: str, default: str | None = None) -> str | None:
        return self._values.get(key, default)


@pytest.fixture()
def handler_class() -> Any:
    """The per-instance Handler class, captured from a port-0 SidecarHTTP."""
    sidecar = SidecarServer(database=":memory:")
    http = SidecarHTTP(sidecar, port=0)
    try:
        yield http.httpd.RequestHandlerClass
    finally:
        http.httpd.server_close()
        sidecar.close()


def _make_handler(handler_class: Any, headers: dict[str, str], body: bytes) -> Any:
    handler = handler_class.__new__(handler_class)
    handler.headers = _FakeHeaders(headers)
    handler.rfile = io.BytesIO(body)
    handler.wfile = io.BytesIO()
    handler.close_connection = False
    return handler


def _read_bounded(
    handler_class: Any, headers: dict[str, str], body: bytes
) -> tuple[Any, list[tuple[int, dict[str, Any]]]]:
    handler = _make_handler(handler_class, headers, body)
    captured: list[tuple[int, dict[str, Any]]] = []
    object.__setattr__(handler, "_json", lambda code, payload: captured.append((code, payload)))
    result = handler._read_body_bounded()
    return result, captured


def test_read_body_bounded_returns_the_full_body(handler_class: Any) -> None:
    result, captured = _read_bounded(handler_class, {"Content-Length": "3"}, b"abc")
    assert result == b"abc"
    assert captured == []


def test_read_body_bounded_incomplete_body_refuses_408_and_closes(handler_class: Any) -> None:
    """A body shorter than Content-Length is refused, never half-consumed (#2283)."""
    result, captured = _read_bounded(handler_class, {"Content-Length": "10"}, b"abc")
    assert result is None
    assert captured == [(408, {"error": "request body incomplete: 3 of 10 bytes"})]
    # The refusal path sets close_connection so an unread remainder cannot
    # smuggle the next request line.
    handler = _make_handler(handler_class, {"Content-Length": "10"}, b"abc")
    object.__setattr__(handler, "_json", lambda code, payload: None)
    handler._read_body_bounded()
    assert handler.close_connection is True


def test_read_body_bounded_zero_length_is_the_empty_object(handler_class: Any) -> None:
    result, captured = _read_bounded(handler_class, {"Content-Length": "0"}, b"")
    assert result == b"{}"
    assert captured == []


def test_read_body_bounded_missing_length_is_the_empty_object(handler_class: Any) -> None:
    result, captured = _read_bounded(handler_class, {}, b"")
    assert result == b"{}"
    assert captured == []


def test_read_body_bounded_malformed_length_refuses_400(handler_class: Any) -> None:
    result, captured = _read_bounded(handler_class, {"Content-Length": "abc"}, b"")
    assert result is None
    assert captured == [(400, {"error": "invalid Content-Length: 'abc'"})]


def test_read_body_bounded_over_limit_refuses_413(handler_class: Any) -> None:
    result, captured = _read_bounded(
        handler_class,
        {"Content-Length": str(MAX_SIDECAR_BODY_BYTES + 1)},
        b"abc",
    )
    assert result is None
    assert captured == [
        (
            413,
            {"error": f"request body exceeds {MAX_SIDECAR_BODY_BYTES} bytes"},
        )
    ]


def test_read_body_bounded_refuses_chunked_encoding(handler_class: Any) -> None:
    result, captured = _read_bounded(handler_class, {"Transfer-Encoding": "chunked"}, b"0\r\n\r\n")
    assert result is None
    assert captured == [(400, {"error": "chunked Transfer-Encoding is not supported"})]


# --- continuum_recovery_advisory failure arms (#2230) ----------------------- #


@pytest.fixture(autouse=True)
def _no_confirm_token(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep the confirmation gate deterministic (issue #201)."""
    monkeypatch.delenv(CONFIRM_ENV_VAR, raising=False)


@pytest.fixture
def server_ctx() -> Iterator[tuple[Any, Any]]:
    """A server whose caller is authorized to mutate."""
    from continuum.storage import SQLiteStorage

    storage = SQLiteStorage(":memory:")
    server, ctx = build_server(
        storage=storage, policy=AuthorizationPolicy([TEST_CLIENT])
    )
    yield server, ctx
    ctx.close()


async def _call(server: Any, name: str, **arguments: Any) -> dict[str, Any]:
    """Invoke a tool the way a client would and parse its JSON result."""
    result = await server.call_tool(name, arguments, context=_ctx(TEST_CLIENT))
    assert result.content, f"{name} returned no content"
    return json.loads(result.content[0].text)


async def _seed_run(server: Any, run_id: str = "run_1") -> None:
    await _call(
        server,
        "continuum_record_progress",
        run_id=run_id,
        completed=20,
        total=100,
        goal="Analyze 100 documents",
    )


@pytest.mark.asyncio
async def test_advisory_reports_no_liveness_when_its_probe_fails(
    server_ctx: tuple[Any, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    """A failing liveness probe degrades to an empty verdict, never an error."""

    def _boom(storage: Any, run_id: str) -> dict[str, Any]:
        raise RuntimeError("health store down")

    monkeypatch.setattr("continuum.recovery.health.advisory_for_storage", _boom)
    server, _ = server_ctx
    await _seed_run(server)
    payload = await _call(server, "continuum_recovery_advisory", run_id="run_1")

    assert payload["liveness"] == {"breached": False, "silence_seconds": None}


@pytest.mark.asyncio
async def test_advisory_carries_a_generated_trajectory_report(
    server_ctx: tuple[Any, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    """A trajectory report that exists is carried through as JSON."""

    class _StubReport:
        def model_dump(self, *, mode: str = "json") -> dict[str, Any]:
            return {"x": 1}

    monkeypatch.setattr(
        "continuum.analysis.trajectory_report.health_maybe_generate_trajectory_report",
        lambda storage, run_id: _StubReport(),
    )
    server, _ = server_ctx
    await _seed_run(server)
    payload = await _call(server, "continuum_recovery_advisory", run_id="run_1")

    assert payload["trajectory_report"] == {"x": 1}


@pytest.mark.asyncio
async def test_advisory_omits_the_trajectory_report_when_generation_fails(
    server_ctx: tuple[Any, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    """A failing trajectory generator is swallowed; the advisory still answers."""

    def _boom(storage: Any, run_id: str) -> None:
        raise RuntimeError("trajectory store down")

    monkeypatch.setattr(
        "continuum.analysis.trajectory_report.health_maybe_generate_trajectory_report",
        _boom,
    )
    server, _ = server_ctx
    await _seed_run(server)
    payload = await _call(server, "continuum_recovery_advisory", run_id="run_1")

    assert payload["trajectory_report"] is None


@pytest.mark.asyncio
async def test_advisory_marks_fatigue_unavailable_when_its_probe_fails(
    server_ctx: tuple[Any, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    """A failing fatigue probe degrades to an unavailable status, never an error."""

    def _boom(storage: Any, run_id: str) -> dict[str, Any]:
        raise RuntimeError("fatigue store down")

    monkeypatch.setattr("continuum.recovery.fatigue.fatigue_advisory", _boom)
    server, _ = server_ctx
    await _seed_run(server)
    payload = await _call(server, "continuum_recovery_advisory", run_id="run_1")

    assert payload["reviewer_fatigue"] == {
        "status": "unavailable",
        "error": "fatigue store down",
    }
