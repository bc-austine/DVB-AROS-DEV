#!/usr/bin/env python3
"""Validate a DVB-AROS PR completion report.

Deterministic, stdlib-only check used by CI and local verification.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path

REQUIRED_HEADINGS = [
    "Executive Summary",
    "Objectives and Scope",
    "Requirements Addressed",
    "Implementation Details",
    "Files Changed",
    "Architecture and Design Decisions",
    "Tests Executed",
    "Test Results",
    "Static Analysis and Quality Checks",
    "Security and Secrets Checks",
    "CI/CD Evidence",
    "Known Limitations",
    "Outstanding Issues and Blockers",
    "Deviations from the Approved Task",
    "Handover and Recommended Next Steps",
    "Approval Required",
]

PLACEHOLDER_PATTERNS = [
    re.compile(r"^\s*(tbd|todo|n/?a|none|pending)\s*[.!]?\s*$", re.IGNORECASE),
    re.compile(r"<[^>\n]+>"),
    re.compile(r"\b(to be filled|fill in|insert here|coming soon|lorem ipsum)\b", re.IGNORECASE),
]

HEADING_RE = re.compile(r"^(#{1,6})\s+(.*?)\s*$")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pr-number", help="Pull request number (e.g. 8).")
    parser.add_argument(
        "--report-path",
        help="Explicit report path. Defaults to documentation/implementation/pr-reports/PR-<n>-completion-report.md.",
    )
    parser.add_argument(
        "--event-path",
        default=os.environ.get("GITHUB_EVENT_PATH"),
        help="GitHub event JSON path (defaults to GITHUB_EVENT_PATH).",
    )
    parser.add_argument(
        "--event-name",
        default=os.environ.get("GITHUB_EVENT_NAME"),
        help="GitHub event name (defaults to GITHUB_EVENT_NAME).",
    )
    return parser.parse_args()


def read_pr_number(args: argparse.Namespace) -> str | None:
    if args.pr_number:
        return str(args.pr_number).strip()
    event_name = (args.event_name or "").strip()
    event_path = args.event_path
    if not event_path or not Path(event_path).is_file():
        return None
    try:
        payload = json.loads(Path(event_path).read_text(encoding="utf-8"))
    except Exception:
        return None
    if event_name == "pull_request":
        number = payload.get("number") or payload.get("pull_request", {}).get("number")
        return str(number) if number is not None else None
    # workflow_dispatch/push: allow explicit PR number in inputs if present.
    inputs = payload.get("inputs", {}) if isinstance(payload.get("inputs"), dict) else {}
    for key in ("pr_number", "pr-number", "pull_request_number"):
        value = inputs.get(key)
        if value:
            return str(value).strip()
    return None


def extract_sections(text: str) -> dict[str, str]:
    lines = text.splitlines()
    sections: dict[str, list[str]] = {}
    current: str | None = None
    for line in lines:
        match = HEADING_RE.match(line)
        if match:
            title = match.group(2).strip()
            # Normalise markdown anchors/formatting in headings.
            title = re.sub(r"\s+#+$", "", title).strip()
            if title in REQUIRED_HEADINGS:
                current = title
                sections.setdefault(current, [])
                continue
            # Non-required heading: keep capturing if we are inside a required section,
            # because sections may contain subsections (e.g. ### In scope).
        if current is not None:
            sections[current].append(line)
    return {name: "\n".join(body).strip() for name, body in sections.items()}


def is_placeholder_or_empty(body: str) -> bool:
    stripped = body.strip()
    if not stripped:
        return True
    # Remove common markdown bullets/checkbox markers for substance check.
    content_lines = []
    for raw in stripped.splitlines():
        line = re.sub(r"^\s*([-*+]|\d+[.)])\s+(\[[ xX]\]\s+)?", "", raw).strip()
        if line:
            content_lines.append(line)
    if not content_lines:
        return True
    substantive = []
    for line in content_lines:
        if any(pattern.search(line) for pattern in PLACEHOLDER_PATTERNS):
            continue
        # Ignore pure separators.
        if re.fullmatch(r"[-_=* ]+", line):
            continue
        substantive.append(line)
    if not substantive:
        return True
    # Require some actual descriptive content.
    joined = "\n".join(substantive)
    if len(joined) < 20:
        return True
    # Reject sections that are only a placeholder phrase repeated.
    unique = {line.lower() for line in substantive}
    return len(unique) == 1 and len(substantive) <= 2 and len(joined) < 40


def validate_report(path: Path) -> list[str]:
    errors: list[str] = []
    if not path.is_file():
        return [f"Missing PR completion report: {path.as_posix()}"]
    text = path.read_text(encoding="utf-8")
    sections = extract_sections(text)
    for heading in REQUIRED_HEADINGS:
        if heading not in sections:
            errors.append(f"Missing required heading: '## {heading}'")
            continue
        if is_placeholder_or_empty(sections[heading]):
            errors.append(f"Section is empty or placeholder-only: '{heading}'")
    # Basic integrity guardrails.
    lower = text.lower()
    if "api key" in lower and "never" not in lower and "no api keys" not in lower:
        # Do not fail on the phrase itself; only a weak heuristic. Avoid false positives by not enforcing.
        pass
    return errors


def main() -> int:
    args = parse_args()
    pr_number = read_pr_number(args)
    event_name = (args.event_name or "").strip()

    if args.report_path:
        report_path = Path(args.report_path)
    elif pr_number:
        report_path = Path(f"documentation/implementation/pr-reports/PR-{pr_number}-completion-report.md")
    else:
        if event_name == "pull_request":
            print("ERROR: Pull request event but PR number could not be determined.", file=sys.stderr)
            return 2
        print("No PR number available; skipping PR completion report validation.")
        return 0

    errors = validate_report(report_path)
    if errors:
        print(f"PR completion report validation FAILED for {report_path.as_posix()}:", file=sys.stderr)
        for error in errors:
            print(f"- {error}", file=sys.stderr)
        return 1

    print(f"PR completion report validation passed: {report_path.as_posix()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
