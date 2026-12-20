from __future__ import annotations

import json
from pathlib import Path


def test_evaluation_opencode_shell_permissions_are_exact_and_deny_by_default() -> None:
    config_path = Path(__file__).resolve().parents[2] / "opencode.json"
    config = json.loads(config_path.read_text(encoding="utf-8"))
    permissions = config["permissions"]

    assert permissions[0] == {
        "action": "*",
        "resource": "*",
        "effect": "deny",
    }
    shell_allows = {
        item["resource"]
        for item in permissions
        if item["action"] == "shell" and item["effect"] == "allow"
    }
    assert shell_allows == {
        "git status --short",
        "git diff",
        "git diff --check",
        "git log -5 --oneline",
        "git ls-files",
        "git branch --show-current",
        "python -m pytest",
        "python -m compileall -q src tests",
        "python -m pip check",
        "python scripts/run_mvp_demo.py",
    }
    assert all("*" not in command and "?" not in command for command in shell_allows)
    assert not any(
        item["action"] in {"execute", "webfetch", "websearch", "subagent", "skill"}
        and item["effect"] == "allow"
        for item in permissions
    )
