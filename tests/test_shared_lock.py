from __future__ import annotations

import pytest

from scripts.runner import shared_lock
from scripts.runner.shared_lock import (
    GlobalLease,
    SharedLockBusy,
    SharedLockError,
    recover_stale_lock,
)


OWNER = "owner-123"
LOCK_SHA = "a" * 40
NEXT_SHA = "b" * 40
BASE_SHA = "c" * 40
REPO = "bc-austine/DVB-AROS-DEV"


def make_lease() -> GlobalLease:
    return GlobalLease(REPO, OWNER, "task-1", "feat/phases-2-8-mvp-integration", current_sha=LOCK_SHA)


def test_acquire_creates_one_atomic_shared_ref(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = []

    def fake_gh(repo, method, endpoint, payload=None):
        calls.append((method, endpoint, payload))
        if method == "GET":
            return {"object": {"sha": BASE_SHA}}
        if method == "POST":
            return {}
        raise AssertionError((method, endpoint))

    monkeypatch.setattr(shared_lock, "_gh", fake_gh)
    monkeypatch.setattr(shared_lock, "_create_lock_commit", lambda repo, parent, record: LOCK_SHA)
    lease = GlobalLease(REPO, OWNER, "task-1", "feat/phases-2-8-mvp-integration")

    assert lease.acquire() == LOCK_SHA
    assert lease.current_sha == LOCK_SHA
    assert calls[-1][0] == "POST"
    assert calls[-1][2] == {"ref": "refs/heads/aros-coordination/opencode-active", "sha": LOCK_SHA}


def test_acquire_reports_concurrent_ref_creation_as_busy(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fake_gh(repo, method, endpoint, payload=None):
        if method == "GET":
            return {"object": {"sha": BASE_SHA}}
        raise SharedLockError("HTTP 422: Reference already exists")

    monkeypatch.setattr(shared_lock, "_gh", fake_gh)
    monkeypatch.setattr(shared_lock, "_create_lock_commit", lambda repo, parent, record: LOCK_SHA)
    lease = GlobalLease(REPO, OWNER, "task-1", "feat/phases-2-8-mvp-integration")
    with pytest.raises(SharedLockBusy):
        lease.acquire()


def test_shared_lock_is_restricted_to_dev_and_allowlisted_branches() -> None:
    with pytest.raises(SharedLockError, match="DEV repository"):
        GlobalLease("owner/other", OWNER, "task-1", "main")
    with pytest.raises(SharedLockError, match="allowlist"):
        GlobalLease(REPO, OWNER, "task-1", "release/prod")


def test_heartbeat_refuses_when_shared_ref_owner_sha_changes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(shared_lock, "_ref", lambda repo: {"object": {"sha": NEXT_SHA}})
    with pytest.raises(SharedLockError, match="ownership was lost"):
        make_lease().heartbeat()


def test_heartbeat_refuses_owner_record_mismatch(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(shared_lock, "_ref", lambda repo: {"object": {"sha": LOCK_SHA}})
    monkeypatch.setattr(shared_lock, "_read_lock_record", lambda repo, sha: {"owner_id": "someone-else"})
    with pytest.raises(SharedLockError, match="owner record mismatch"):
        make_lease().heartbeat()


def test_heartbeat_uses_non_force_update_and_advances_owned_sha(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = []
    refs = iter(
        [
            {"object": {"sha": LOCK_SHA}},
            {"object": {"sha": NEXT_SHA}},
        ]
    )
    monkeypatch.setattr(shared_lock, "_ref", lambda repo: next(refs))
    monkeypatch.setattr(
        shared_lock,
        "_read_lock_record",
        lambda repo, sha: {"owner_id": OWNER, "heartbeat_at": "old"},
    )
    monkeypatch.setattr(shared_lock, "_create_lock_commit", lambda repo, parent, record: NEXT_SHA)

    def fake_gh(repo, method, endpoint, payload=None):
        calls.append((method, payload))
        return {}

    monkeypatch.setattr(shared_lock, "_gh", fake_gh)
    lease = make_lease()

    assert lease.heartbeat() == NEXT_SHA
    assert lease.current_sha == NEXT_SHA
    assert calls == [("PATCH", {"sha": NEXT_SHA, "force": False})]


def test_heartbeat_fails_closed_when_non_force_update_is_rejected(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(shared_lock, "_ref", lambda repo: {"object": {"sha": LOCK_SHA}})
    monkeypatch.setattr(shared_lock, "_read_lock_record", lambda repo, sha: {"owner_id": OWNER})
    monkeypatch.setattr(shared_lock, "_create_lock_commit", lambda repo, parent, record: NEXT_SHA)

    def fail_patch(repo, method, endpoint, payload=None):
        raise SharedLockError("non-fast-forward")

    monkeypatch.setattr(shared_lock, "_gh", fail_patch)
    with pytest.raises(SharedLockError, match="ownership is uncertain"):
        make_lease().heartbeat()


def test_release_never_deletes_a_different_owners_ref(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(shared_lock, "_ref", lambda repo: {"object": {"sha": NEXT_SHA}})
    with pytest.raises(SharedLockError, match="another execution"):
        make_lease().release()


def test_release_checks_owner_record_before_deleting(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = []
    monkeypatch.setattr(shared_lock, "_ref", lambda repo: {"object": {"sha": LOCK_SHA}})
    monkeypatch.setattr(shared_lock, "_read_lock_record", lambda repo, sha: {"owner_id": OWNER})
    monkeypatch.setattr(shared_lock, "_gh", lambda repo, method, endpoint, payload=None: calls.append(method) or {})
    lease = make_lease()

    lease.release()

    assert calls == ["DELETE"]
    assert lease.current_sha is None


def test_stale_recovery_requires_explicit_confirmation() -> None:
    with pytest.raises(SharedLockError, match="confirmation"):
        recover_stale_lock(
            repo=REPO,
            expected_sha=LOCK_SHA,
            confirmed_owner_id=OWNER,
            owner_confirmed_dead=False,
        )


def test_stale_recovery_refuses_changed_sha_and_owner(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(shared_lock, "_ref", lambda repo: {"object": {"sha": NEXT_SHA}})
    with pytest.raises(SharedLockError, match="SHA changed"):
        recover_stale_lock(
            repo=REPO,
            expected_sha=LOCK_SHA,
            confirmed_owner_id=OWNER,
            owner_confirmed_dead=True,
        )


def test_stale_recovery_refuses_active_actions_owner(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(shared_lock, "_ref", lambda repo: {"object": {"sha": LOCK_SHA}})
    monkeypatch.setattr(
        shared_lock,
        "_read_lock_record",
        lambda repo, sha: {
            "owner_id": OWNER,
            "environment": "github-actions",
            "run_id": "12345",
        },
    )
    monkeypatch.setattr(
        shared_lock,
        "_gh",
        lambda repo, method, endpoint, payload=None: {"status": "in_progress"},
    )
    with pytest.raises(SharedLockError, match="run is active"):
        recover_stale_lock(
            repo=REPO,
            expected_sha=LOCK_SHA,
            confirmed_owner_id=OWNER,
            owner_confirmed_dead=True,
        )
