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
OTHER_OWNER = "owner-456"
LOCK_SHA = "a" * 40
NEXT_SHA = "b" * 40
BASE_SHA = "c" * 40
REPO = "bc-austine/DVB-AROS-DEV"
BASE_BRANCH = "feat/phases-2-8-mvp-integration"


def make_lease() -> GlobalLease:
    return GlobalLease(REPO, OWNER, "task-1", BASE_BRANCH, current_sha=LOCK_SHA)


def test_acquire_creates_one_atomic_shared_ref_and_verifies_owner(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = []
    refs = iter([None, {"object": {"sha": LOCK_SHA}}, {"object": {"sha": LOCK_SHA}}])

    def fake_gh(repo, method, endpoint, payload=None):
        calls.append((method, endpoint, payload))
        if method == "GET":
            return {"object": {"sha": BASE_SHA}}
        if method == "POST":
            return {}
        raise AssertionError((method, endpoint))

    monkeypatch.setattr(shared_lock, "_ref", lambda repo: next(refs))
    monkeypatch.setattr(shared_lock, "_read_lock_record", lambda repo, sha: {"owner_id": OWNER, "state": "active"})
    monkeypatch.setattr(shared_lock, "_gh", fake_gh)
    monkeypatch.setattr(shared_lock, "_create_lock_commit", lambda repo, parent, record: LOCK_SHA)
    lease = GlobalLease(REPO, OWNER, "task-1", BASE_BRANCH)

    assert lease.acquire() == LOCK_SHA
    assert lease.current_sha == LOCK_SHA
    assert calls[-1][0] == "POST"
    assert calls[-1][2] == {"ref": "refs/heads/aros-coordination/opencode-active", "sha": LOCK_SHA}


def test_acquire_reports_concurrent_first_ref_creation_as_busy(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(shared_lock, "_ref", lambda repo: None)
    monkeypatch.setattr(shared_lock, "_create_lock_commit", lambda repo, parent, record: LOCK_SHA)

    def fake_gh(repo, method, endpoint, payload=None):
        if method == "GET":
            return {"object": {"sha": BASE_SHA}}
        raise SharedLockError("HTTP 422: Reference already exists")

    monkeypatch.setattr(shared_lock, "_gh", fake_gh)
    lease = GlobalLease(REPO, OWNER, "task-1", BASE_BRANCH)
    with pytest.raises(SharedLockBusy):
        lease.acquire()


def test_acquire_refuses_an_active_existing_lock(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(shared_lock, "_ref", lambda repo: {"object": {"sha": LOCK_SHA}})
    monkeypatch.setattr(shared_lock, "_read_lock_record", lambda repo, sha: {"state": "active"})
    monkeypatch.setattr(shared_lock, "_gh", lambda *args, **kwargs: {"object": {"sha": BASE_SHA}})
    lease = GlobalLease(REPO, OWNER, "task-1", BASE_BRANCH)
    with pytest.raises(SharedLockBusy):
        lease.acquire()


def test_acquire_advances_a_released_lock_with_compare_and_swap(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    refs = iter(
        [
            {"object": {"sha": LOCK_SHA}},
            {"object": {"sha": NEXT_SHA}},
            {"object": {"sha": NEXT_SHA}},
        ]
    )
    records = {
        LOCK_SHA: {"owner_id": OTHER_OWNER, "state": "released"},
        NEXT_SHA: {"owner_id": OWNER, "state": "active"},
    }
    calls = []
    monkeypatch.setattr(shared_lock, "_ref", lambda repo: next(refs))
    monkeypatch.setattr(shared_lock, "_read_lock_record", lambda repo, sha: records[sha])
    monkeypatch.setattr(shared_lock, "_create_lock_commit", lambda repo, parent, record: NEXT_SHA)

    def fake_gh(repo, method, endpoint, payload=None):
        calls.append((method, payload))
        if method == "GET":
            return {"object": {"sha": BASE_SHA}}
        return {}

    monkeypatch.setattr(shared_lock, "_gh", fake_gh)
    lease = GlobalLease(REPO, OWNER, "task-2", BASE_BRANCH)

    assert lease.acquire() == NEXT_SHA
    assert calls[-1] == ("PATCH", {"sha": NEXT_SHA, "force": False})


def test_acquire_released_lock_race_fails_closed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(shared_lock, "_ref", lambda repo: {"object": {"sha": LOCK_SHA}})
    monkeypatch.setattr(shared_lock, "_read_lock_record", lambda repo, sha: {"state": "released"})
    monkeypatch.setattr(shared_lock, "_create_lock_commit", lambda repo, parent, record: NEXT_SHA)

    def fail_patch(repo, method, endpoint, payload=None):
        if method == "GET":
            return {"object": {"sha": BASE_SHA}}
        raise SharedLockError("non-fast-forward")

    monkeypatch.setattr(shared_lock, "_gh", fail_patch)
    lease = GlobalLease(REPO, OWNER, "task-2", BASE_BRANCH)
    with pytest.raises(SharedLockBusy, match="race"):
        lease.acquire()


def test_shared_lock_is_restricted_to_dev_and_current_mvp_branch() -> None:
    with pytest.raises(SharedLockError, match="DEV repository"):
        GlobalLease("owner/other", OWNER, "task-1", BASE_BRANCH)
    with pytest.raises(SharedLockError, match="allowlist"):
        GlobalLease(REPO, OWNER, "task-1", "main")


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
    monkeypatch.setattr(
        shared_lock, "_read_lock_record",
        lambda repo, sha: {"owner_id": OTHER_OWNER, "state": "active"},
    )
    with pytest.raises(SharedLockError, match="owner/state mismatch"):
        make_lease().heartbeat()


def test_heartbeat_uses_non_force_update_and_advances_owned_sha(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = []
    refs = iter(
        [
            {"object": {"sha": LOCK_SHA}},
            {"object": {"sha": LOCK_SHA}},
            {"object": {"sha": NEXT_SHA}},
            {"object": {"sha": NEXT_SHA}},
        ]
    )
    monkeypatch.setattr(shared_lock, "_ref", lambda repo: next(refs))
    monkeypatch.setattr(
        shared_lock,
        "_read_lock_record",
        lambda repo, sha: {"owner_id": OWNER, "state": "active", "heartbeat_at": "old"},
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
    monkeypatch.setattr(
        shared_lock, "_read_lock_record",
        lambda repo, sha: {"owner_id": OWNER, "state": "active"},
    )
    monkeypatch.setattr(shared_lock, "_create_lock_commit", lambda repo, parent, record: NEXT_SHA)

    def fail_patch(repo, method, endpoint, payload=None):
        raise SharedLockError("non-fast-forward")

    monkeypatch.setattr(shared_lock, "_gh", fail_patch)
    with pytest.raises(SharedLockError, match="ownership is uncertain"):
        make_lease().heartbeat()


def test_release_never_updates_a_different_owners_ref(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(shared_lock, "_ref", lambda repo: {"object": {"sha": NEXT_SHA}})
    with pytest.raises(SharedLockError, match="another execution"):
        make_lease().release()


def test_release_marks_owner_record_released_with_compare_and_swap(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    refs = iter(
        [
            {"object": {"sha": LOCK_SHA}},
            {"object": {"sha": NEXT_SHA}},
        ]
    )
    captured = []
    monkeypatch.setattr(shared_lock, "_ref", lambda repo: next(refs))
    monkeypatch.setattr(
        shared_lock, "_read_lock_record",
        lambda repo, sha: {"owner_id": OWNER, "state": "active"},
    )

    def create_commit(repo, parent, record):
        captured.append(record.copy())
        return NEXT_SHA

    calls = []
    monkeypatch.setattr(shared_lock, "_create_lock_commit", create_commit)
    monkeypatch.setattr(
        shared_lock,
        "_gh",
        lambda repo, method, endpoint, payload=None: calls.append((method, payload)) or {},
    )
    lease = make_lease()

    lease.release()

    assert captured[0]["state"] == "released"
    assert calls == [("PATCH", {"sha": NEXT_SHA, "force": False})]
    assert lease.current_sha is None


def test_release_compare_and_swap_failure_preserves_uncertain_state(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(shared_lock, "_ref", lambda repo: {"object": {"sha": LOCK_SHA}})
    monkeypatch.setattr(
        shared_lock, "_read_lock_record",
        lambda repo, sha: {"owner_id": OWNER, "state": "active"},
    )
    monkeypatch.setattr(shared_lock, "_create_lock_commit", lambda repo, parent, record: NEXT_SHA)

    def fail_patch(repo, method, endpoint, payload=None):
        raise SharedLockError("non-fast-forward")

    monkeypatch.setattr(shared_lock, "_gh", fail_patch)
    lease = make_lease()
    with pytest.raises(SharedLockError, match="compare-and-swap"):
        lease.release()
    assert lease.current_sha == LOCK_SHA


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
            "state": "active",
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


def test_stale_recovery_marks_owner_released_without_deleting_ref(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    refs = iter(
        [
            {"object": {"sha": LOCK_SHA}},
            {"object": {"sha": NEXT_SHA}},
        ]
    )
    captured = []
    monkeypatch.setattr(shared_lock, "_ref", lambda repo: next(refs))
    monkeypatch.setattr(
        shared_lock,
        "_read_lock_record",
        lambda repo, sha: {
            "owner_id": OWNER,
            "state": "active",
            "environment": "local",
            "run_id": None,
        },
    )

    def create_commit(repo, parent, record):
        captured.append(record.copy())
        return NEXT_SHA

    calls = []
    monkeypatch.setattr(shared_lock, "_create_lock_commit", create_commit)
    monkeypatch.setattr(
        shared_lock,
        "_gh",
        lambda repo, method, endpoint, payload=None: calls.append((method, payload)) or {},
    )

    result = recover_stale_lock(
        repo=REPO,
        expected_sha=LOCK_SHA,
        confirmed_owner_id=OWNER,
        owner_confirmed_dead=True,
    )

    assert result == NEXT_SHA
    assert captured[0]["state"] == "released"
    assert calls == [("PATCH", {"sha": NEXT_SHA, "force": False})]

def test_verify_rechecks_ref_after_reading_owner_record(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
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
        lambda repo, sha: {"owner_id": OWNER, "state": "active"},
    )
    with pytest.raises(SharedLockError, match="changed during verification"):
        make_lease().verify()

def test_local_process_lock_is_exclusive_and_releases(tmp_path) -> None:
    path = tmp_path / ".dvbaros" / "locks" / "opencode.lock"
    first = shared_lock.LocalProcessLock(path)
    second = shared_lock.LocalProcessLock(path)

    first.acquire()
    with pytest.raises(SharedLockBusy):
        second.acquire()

    first.release()
    second.acquire()
    second.release()


def test_local_process_lock_rejects_double_acquire_and_release_is_idempotent(
    tmp_path,
) -> None:
    lock = shared_lock.LocalProcessLock(tmp_path / "opencode.lock")
    lock.release()
    lock.acquire()
    with pytest.raises(SharedLockError, match="already holds"):
        lock.acquire()
    lock.release()
    lock.release()

def test_local_and_actions_contenders_cannot_both_own_shared_ref(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    state = {"sha": None, "record": None}
    created = {}

    def fake_ref(repo):
        if state["sha"] is None:
            return None
        return {"object": {"sha": state["sha"]}}

    def create_commit(repo, parent, record):
        sha = "d" * 40 if not created else "e" * 40
        created[sha] = record.copy()
        return sha

    def fake_gh(repo, method, endpoint, payload=None):
        if method == "GET":
            return {"object": {"sha": BASE_SHA}}
        if method == "POST":
            if state["sha"] is not None:
                raise SharedLockError("HTTP 422: Reference already exists")
            state["sha"] = payload["sha"]
            state["record"] = created[payload["sha"]]
            return {}
        raise AssertionError((method, endpoint))

    monkeypatch.setattr(shared_lock, "_ref", fake_ref)
    monkeypatch.setattr(shared_lock, "_read_lock_record", lambda repo, sha: state["record"])
    monkeypatch.setattr(shared_lock, "_create_lock_commit", create_commit)
    monkeypatch.setattr(shared_lock, "_gh", fake_gh)

    local = GlobalLease(REPO, "local-owner", "task-local", BASE_BRANCH)
    assert local.acquire() == "d" * 40

    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    actions = GlobalLease(REPO, "actions-owner", "task-actions", BASE_BRANCH)
    with pytest.raises(SharedLockBusy):
        actions.acquire()

    assert state["record"]["owner_id"] == "local-owner"
    assert state["record"]["state"] == "active"
