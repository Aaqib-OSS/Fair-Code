"""Checks of scripts/contributors-areas.json that need the list of tracked files (#1375).

`contributors_write.area_rule_problems` already reports a rule that names an area the table lacks, and the area test reports a tracked
top-level path that no rule covers. This is the third direction: a rule whose `match` is neither a prefix nor a suffix of any tracked
file, which is what a rename leaves behind (`faircode/models` renamed, the rule stays and `--stub` quietly stops suggesting its area).
A rule that is meant to stay, for a path that does not exist yet, is listed in the file's `keep` object with a reason.
"""
from __future__ import annotations

import json
from pathlib import Path

AREAS_FILE = Path(__file__).resolve().parent / "contributors-areas.json"


def load_area_keep(path: Path = AREAS_FILE) -> dict[str, str]:
    """{rule match: reason} from `keep` in the JSON file: the rules allowed to match nothing. A missing file or key is no entries; an
    entry without a reason, or a `keep` that is not an object, is an error, so every exception says why it exists."""
    if not Path(path).is_file():
        return {}
    keep = json.loads(Path(path).read_text(encoding="utf-8")).get("keep", {})
    if not isinstance(keep, dict):
        raise ValueError(f"{path}: keep must be an object of rule match: reason")
    for match, reason in keep.items():
        if not isinstance(reason, str) or not reason.strip():
            raise ValueError(f"{path}: keep entry {match!r} needs a reason")
    return {match: reason.strip() for match, reason in keep.items()}


def stale_area_rules(files: list[str], rules: list[tuple[str, str]], keep: dict[str, str] | None = None) -> list[str]:
    """Problems for the rules that match no path of `files` and are not in `keep`, and for `keep` entries that name no rule or that now
    match a path (the exception is no longer needed). Empty when everything is in use."""
    keep = keep or {}
    matches = {match: any(path.startswith(match) or path.endswith(match) for path in files) for match, _ in rules}
    problems = [f"the rule for {match!r} ({area}) matches no tracked file: remove it, fix its path, or list it under keep with a reason"
                for match, area in rules if not matches[match] and match not in keep]
    for match in keep:
        if match not in matches:
            problems.append(f"keep lists {match!r}, which is not a rule of contributors-areas.json")
        elif matches[match]:
            problems.append(f"keep lists {match!r}, but it matches a tracked file now: remove it from keep")
    return problems
