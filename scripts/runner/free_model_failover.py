#!/usr/bin/env python3
"""Quota-scope-aware selection of explicitly enabled free OpenCode models."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

REGISTRY_PATH = Path(__file__).with_name("free_providers.json")
VALID_ID = re.compile(r"^[a-z0-9][a-z0-9._/-]{1,127}$")


class ProviderPolicyError(ValueError):
    pass


@dataclass(frozen=True)
class ModelRoute:
    provider: str
    model: str
    quota_scope: str
    enabled: bool
    verified_free: bool
    priority: int
    evidence_url: str
    last_verified: str


def load_routes(path: Path = REGISTRY_PATH) -> list[ModelRoute]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if data.get("schema_version") != 1:
        raise ProviderPolicyError("Unsupported free-provider registry schema.")
    routes: list[ModelRoute] = []
    for row in data.get("routes", []):
        required = (
            "provider", "model", "quota_scope", "priority", "evidence_url", "last_verified",
        )
        if any(not row.get(k) for k in required) or "enabled" not in row or "verified_free" not in row:
            raise ProviderPolicyError("Free-provider route is missing required metadata.")
        if not isinstance(row["enabled"], bool) or not isinstance(row["verified_free"], bool):
            raise ProviderPolicyError("Provider enablement and free verification must be booleans.")
        if not VALID_ID.fullmatch(row["provider"]) or not VALID_ID.fullmatch(row["model"]):
            raise ProviderPolicyError("Invalid provider or model identifier.")
        if not row["evidence_url"].startswith("https://"):
            raise ProviderPolicyError("Provider evidence must use HTTPS.")
        try:
            verified_date = date.fromisoformat(row["last_verified"])
        except (TypeError, ValueError) as exc:
            raise ProviderPolicyError("Provider last_verified must be an ISO date.") from exc
        verification_age = (datetime.now(timezone.utc).date() - verified_date).days
        still_fresh = 0 <= verification_age <= 30
        enabled = row["enabled"] and still_fresh
        verified_free = row["verified_free"] and still_fresh
        if row["enabled"] and not row["verified_free"]:
            raise ProviderPolicyError("Unverified route cannot be enabled.")
        routes.append(ModelRoute(
            provider=row["provider"], model=row["model"], quota_scope=row["quota_scope"],
            enabled=enabled, verified_free=verified_free,
            priority=int(row["priority"]), evidence_url=row["evidence_url"],
            last_verified=row["last_verified"],
        ))
    return sorted(routes, key=lambda route: route.priority)


def classify_failure(message: str) -> str:
    value = message.lower()
    if any(x in value for x in ("provider.free-limit", "free usage limit", "quota exceeded", "insufficient_quota", "billing hard limit")):
        return "provider_quota"
    if any(x in value for x in ("model unavailable", "model not found", "model overloaded", "model is overloaded")):
        return "model_scoped"
    if any(x in value for x in ("unauthorized", "invalid api key", "authentication failed", "forbidden")):
        return "authentication"
    if any(x in value for x in ("connection reset", "service unavailable", "gateway timeout", "temporarily unavailable")):
        return "provider_outage"
    if "429" in value or "rate limit" in value:
        return "ambiguous_quota"
    return "unknown"


def next_route(
    routes: list[ModelRoute],
    current: ModelRoute,
    failure: str,
    attempted: set[str],
    blocked_scopes: set[str] | None = None,
) -> ModelRoute | None:
    if failure in {"authentication", "unknown"}:
        return None
    blocked = blocked_scopes or set()
    candidates = [
        r for r in routes
        if r.enabled and r.verified_free and r.model not in attempted
        and r.quota_scope not in blocked
    ]
    if failure == "model_scoped":
        same_provider = [
            r for r in candidates
            if r.provider == current.provider and r.model != current.model
        ]
        if same_provider:
            return same_provider[0]
        # If every model in this provider is model-specifically unavailable,
        # move to a genuinely independent provider rather than stop prematurely.
        candidates = [
            r for r in candidates
            if r.provider != current.provider and r.quota_scope != current.quota_scope
        ]
    else:
        # Never revisit any quota scope already exhausted or marked unavailable.
        candidates = [
            r for r in candidates
            if r.provider != current.provider and r.quota_scope != current.quota_scope
        ]
    return candidates[0] if candidates else None


def main() -> int:
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--registry", type=Path, default=REGISTRY_PATH)
    parser.add_argument("--list", action="store_true")
    args = parser.parse_args()
    routes = load_routes(args.registry)
    if args.list:
        print(json.dumps([r.__dict__ for r in routes], indent=2))
    else:
        print(f"{len([r for r in routes if r.enabled and r.verified_free])} verified enabled free routes")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
