from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from scripts.runner.free_model_failover import (
    ModelRoute, REGISTRY_PATH, classify_failure, load_routes, next_route,
)
from scripts.runner.distributed_runtime import (
    CoordinationError, LockBusyError, GlobalLease, LocalProcessLock, detect_opencode_processes,
)


def route(provider: str, model: str, scope: str, priority: int = 1) -> ModelRoute:
    return ModelRoute(provider, model, scope, True, True, priority, "https://provider.example/free", "2026-12-19")


def test_provider_quota_skips_same_quota_scope() -> None:
    routes = [route("opencode", "opencode/a", "shared", 1), route("opencode", "opencode/b", "shared", 2), route("other", "other/c", "other-account", 3)]
    result = next_route(routes, routes[0], "provider_quota", {"opencode/a"})
    assert result == routes[2]


def test_model_scoped_failure_can_try_same_provider_model() -> None:
    routes = [route("opencode", "opencode/a", "shared", 1), route("opencode", "opencode/b", "shared", 2)]
    assert next_route(routes, routes[0], "model_scoped", {"opencode/a"}) == routes[1]


def test_ambiguous_rate_limit_is_provider_scoped() -> None:
    assert classify_failure("HTTP 429 rate limit") == "ambiguous_quota"
    routes = [route("opencode", "opencode/a", "shared"), route("opencode", "opencode/b", "shared", 2)]
    assert next_route(routes, routes[0], "ambiguous_quota", {"opencode/a"}) is None


def test_auth_failure_never_rotates_provider() -> None:
    assert classify_failure("invalid API key") == "authentication"


def test_registry_rejects_enabled_unverified_route(tmp_path: Path) -> None:
    p = tmp_path / "registry.json"
    p.write_text(json.dumps({"schema_version": 1, "routes": [{
        "provider": "test", "model": "test/model", "quota_scope": "x",
        "enabled": True, "verified_free": False, "priority": 1,
        "evidence_url": "https://example.com", "last_verified": "2026-12-19"
    }]}))
    with pytest.raises(ValueError):
        load_routes(p)


def test_local_lock_is_exclusive_and_releases(tmp_path: Path) -> None:
    path = tmp_path / "opencode.lock"
    first = LocalProcessLock(path)
    second = LocalProcessLock(path)
    first.acquire()
    with pytest.raises(CoordinationError):
        second.acquire()
    first.release()
    second.acquire()
    second.release()


def test_process_scan_uses_safe_process_identity(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("scripts.runner.distributed_runtime.platform.system", lambda: "Linux")
    monkeypatch.setattr("scripts.runner.distributed_runtime.subprocess.run", lambda *a, **k: subprocess.CompletedProcess(a[0], 0, "111 opencode /usr/bin/opencode\n222 python other\n333 node /usr/local/bin/opencode run\n", ""))
    monkeypatch.setattr("scripts.runner.distributed_runtime.os.getpid", lambda: 999)
    assert detect_opencode_processes() == ["111", "333"]



def test_global_lock_ref_conflict_is_reported_as_busy(monkeypatch: pytest.MonkeyPatch) -> None:
    from scripts.runner import distributed_runtime as runtime

    def fake_gh(repo: str, method: str, endpoint: str, payload=None):
        if method == "GET":
            return {"object": {"sha": "base-sha"}}
        if method == "POST" and endpoint.endswith("git/refs"):
            raise CoordinationError("HTTP 422: Reference already exists")
        raise AssertionError((method, endpoint))

    monkeypatch.setattr(runtime, "_gh", fake_gh)
    monkeypatch.setattr(runtime, "_create_lock_commit", lambda repo, parent, record: "lock-sha")
    lease = GlobalLease("owner/repo", "owner-1", "task-1", "main")
    with pytest.raises(LockBusyError):
        lease.acquire()


def test_global_heartbeat_refuses_when_owner_changed(monkeypatch: pytest.MonkeyPatch) -> None:
    from scripts.runner import distributed_runtime as runtime

    lease = GlobalLease("owner/repo", "owner-1", "task-1", "main", current_sha="my-sha")
    monkeypatch.setattr(runtime, "_ref", lambda repo: {"object": {"sha": "other-sha"}})
    with pytest.raises(CoordinationError, match="ownership was lost"):
        lease.heartbeat()


def test_global_release_refuses_to_delete_another_owner(monkeypatch: pytest.MonkeyPatch) -> None:
    from scripts.runner import distributed_runtime as runtime

    lease = GlobalLease("owner/repo", "owner-1", "task-1", "main", current_sha="my-sha")
    monkeypatch.setattr(runtime, "_ref", lambda repo: {"object": {"sha": "other-sha"}})
    with pytest.raises(CoordinationError, match="Refusing to release"):
        lease.release()



def test_stale_free_provider_route_is_disabled(tmp_path: Path) -> None:
    p = tmp_path / "registry.json"
    p.write_text(json.dumps({"schema_version": 1, "routes": [{
        "provider": "test", "model": "test/model", "quota_scope": "test-account",
        "enabled": True, "verified_free": True, "priority": 1,
        "evidence_url": "https://example.com", "last_verified": "2020-01-01"
    }]}))
    routes = load_routes(p)
    assert routes[0].enabled is False
    assert routes[0].verified_free is False



def test_default_registry_loads_and_keeps_groq_disabled() -> None:
    routes = load_routes(REGISTRY_PATH)
    groq = next(route for route in routes if route.provider == "groq")
    assert groq.enabled is False
    assert groq.verified_free is True



def test_model_specific_failure_uses_independent_provider_after_local_catalogue() -> None:
    routes = [
        route("opencode", "opencode/a", "opencode-account", 1),
        route("opencode", "opencode/b", "opencode-account", 2),
        route("groq", "groq/c", "groq-organisation", 3),
    ]
    result = next_route(routes, routes[1], "model_scoped", {"opencode/a", "opencode/b"})
    assert result == routes[2]



def test_windows_process_scan_returns_only_process_ids(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("scripts.runner.distributed_runtime.platform.system", lambda: "Windows")
    monkeypatch.setattr("scripts.runner.distributed_runtime.os.getpid", lambda: 999)
    monkeypatch.setattr(
        "scripts.runner.distributed_runtime.subprocess.run",
        lambda *a, **k: subprocess.CompletedProcess(
            a[0], 0, '[{"ProcessId": 111, "Name": "node.exe"}, {"ProcessId": 999, "Name": "powershell.exe"}]', ""
        ),
    )
    assert detect_opencode_processes() == ["111"]



def test_failover_never_returns_to_previously_exhausted_provider_scope() -> None:
    routes = [
        route("opencode", "opencode/a", "opencode-account", 1),
        route("opencode", "opencode/b", "opencode-account", 2),
        route("groq", "groq/c", "groq-organisation", 3),
        route("groq", "groq/d", "groq-organisation", 4),
    ]
    first = next_route(routes, routes[0], "provider_quota", {"opencode/a"}, set())
    assert first == routes[2]
    blocked = {"opencode-account", "groq-organisation"}
    second = next_route(routes, first, "provider_quota", {"opencode/a", "groq/c"}, blocked)
    assert second is None
