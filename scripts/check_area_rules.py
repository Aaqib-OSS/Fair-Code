#!/usr/bin/env python3
"""Check scripts/contributors-areas.json against the tracked files (#1415).

`check_contributors.py --stub` suggests a Contributions by area row from the files a pull request changed, using the rules of
scripts/contributors-areas.json. Three things keep those rules honest, and they used to be tests that only the full suite ran, so a commit
that only added files (the website pages, `PRODUCT.md`, `.impeccable/`) passed every hook and turned `main` red:

    * every tracked top-level path matches a rule or is listed in `default_ok` (#1336)
    * every `default_ok` entry is still tracked and has no rule of its own
    * every rule matches some tracked file, unless `keep` lists it with a reason (#1375)

    python3 scripts/check_area_rules.py     # also: make lint and a pre-commit hook

The message names the path and the command that shows what happens to it (`check_contributors.py --explain-area PATH`). Exit code: 0 = all
agree (or no git checkout), 1 = at least one problem.
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

if __package__:
    from .contributors_area_checks import load_area_keep, stale_area_rules
    from .contributors_write import load_area_rules, load_default_ok
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from contributors_area_checks import load_area_keep, stale_area_rules
    from contributors_write import load_area_rules, load_default_ok

ROOT = Path(__file__).resolve().parent.parent


def tracked_files(root: Path = ROOT) -> list[str]:
    done = subprocess.run(["git", "ls-files"], cwd=root, capture_output=True, text=True, timeout=60)
    return done.stdout.splitlines() if done.returncode == 0 else []


def _matches(path: str, rules) -> bool:
    return any(path.startswith(match) or path.endswith(match) for match, _ in rules)


def area_rule_problems_for(files: list[str], rules, default_ok: list[str], keep: dict[str, str] | None = None) -> list[str]:
    """Every problem the three checks find in `files`: unmapped top-level paths, `default_ok` entries that are gone or also have a rule, and
    rules that match nothing (or `keep` entries that no longer need to be kept)."""
    problems = []
    allowed = set(default_ok)
    for top in sorted({path.split("/")[0] for path in files if not _matches(path, rules) and path.split("/")[0] not in allowed}):
        problems.append(f"{top}: no area rule matches it and it is not in default_ok; add a rule or a default_ok entry to "
                        f"scripts/contributors-areas.json (`python3 scripts/check_contributors.py --explain-area {top}` shows where it goes now)")
    tops = {path.split("/")[0] for path in files}
    for name in default_ok:
        if name not in tops:
            problems.append(f"default_ok lists {name}, which is no longer tracked: remove it from scripts/contributors-areas.json")
        elif _matches(name, rules):
            problems.append(f"default_ok lists {name}, which also has an area rule: keep only one of them")
    return problems + stale_area_rules(files, rules, keep)


def main(argv=None) -> int:
    files = tracked_files()
    if not files:
        print("note: not a git checkout (or nothing tracked); the area rules were not checked")
        return 0
    problems = area_rule_problems_for(files, load_area_rules(), load_default_ok(), load_area_keep())
    for problem in problems:
        print(f"  - {problem}")
    if problems:
        print(f"{len(problems)} problem(s) in scripts/contributors-areas.json against the tracked files.")
        return 1
    print(f"OK: every tracked top-level path of {len(files)} files has an area rule or a default_ok entry, and every rule matches a file.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
