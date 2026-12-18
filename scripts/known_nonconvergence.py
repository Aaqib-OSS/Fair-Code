#!/usr/bin/env python3
"""Write or check tests/known-nonconvergence.json from a results directory's PROVENANCE.json (#1386).

The list of `audit/strategy/model` combinations known to stop at max_iter (read by `faircode benchmark --expect-nonconvergence` and
by tests/test_benchmark_convergence.py) used to be typed by hand. `faircode benchmark` records `convergence_warnings` per combination in
each run's `timings` of PROVENANCE.json, so the list can be derived:

    python3 scripts/known_nonconvergence.py results/                                     # print the combinations as JSON
    python3 scripts/known_nonconvergence.py results/ --write tests/known-nonconvergence.json   # rewrite its `combinations`, keep the rest
    python3 scripts/known_nonconvergence.py results/ --check tests/known-nonconvergence.json   # exit 1 when the file differs
    python3 scripts/known_nonconvergence.py results --check --skip-if-unrecorded   # what `make lint` runs: exit 0 with a note while no run has counts (#1397)

Each audit takes its newest run that recorded counts, so a result set built with `--merge` is read as a whole. A directory whose runs
recorded no counts (they predate #1329 and #1341) is an error that says so: nothing is rerun here. Exit code: 0 = printed, written or
identical, 1 = the file differs (--check) or the data is unusable.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_FILE = ROOT / "tests" / "known-nonconvergence.json"


def stopped_combinations(results_dir: Path) -> list[str]:
    """The sorted `audit/strategy/model` combinations that stopped at max_iter in the results of `results_dir`: for each audit, the newest
    run of its PROVENANCE.json that recorded counts decides. Raises ValueError when there is no PROVENANCE.json or no run recorded counts."""
    record = Path(results_dir) / "PROVENANCE.json"
    if not record.is_file():
        raise ValueError(f"{record} not found")
    per_audit: dict[str, set[str]] = {}
    for run in json.loads(record.read_text(encoding="utf-8")).get("runs", []):
        recorded = [t for t in run.get("timings") or [] if "convergence_warnings" in t]
        for audit in {t["audit"] for t in recorded}:
            per_audit[audit] = {f"{t['audit']}/{t['strategy']}/{t['model']}" for t in recorded
                                if t["audit"] == audit and t["convergence_warnings"]}
    if not per_audit:
        raise ValueError(f"no run in {record} recorded convergence counts (older runs did not); rerun `faircode benchmark` to record them")
    return sorted(name for names in per_audit.values() for name in names)


def read_known(path: Path) -> dict:
    """The JSON object of the known list, or an empty one when the file does not exist yet."""
    if not Path(path).is_file():
        return {}
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return data if isinstance(data, dict) else {"combinations": data}


def render(document: dict, combinations: list[str]) -> str:
    return json.dumps({**document, "combinations": combinations}, indent=2) + "\n"


def difference(current: list[str], derived: list[str]) -> tuple[list[str], list[str]]:
    """(missing from the file, no longer stopping): the derived combinations the file lacks and the file's that are no longer derived."""
    return sorted(set(derived) - set(current)), sorted(set(current) - set(derived))


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("results_dir", type=Path, help="a results directory holding PROVENANCE.json")
    parser.add_argument("--write", type=Path, metavar="FILE", nargs="?", const=DEFAULT_FILE,
                        help="rewrite FILE's combinations (default tests/known-nonconvergence.json), keeping its other keys")
    parser.add_argument("--check", type=Path, metavar="FILE", nargs="?", const=DEFAULT_FILE,
                        help="exit 1 when FILE's combinations differ from the results (default tests/known-nonconvergence.json)")
    parser.add_argument("--skip-if-unrecorded", action="store_true",
                        help="exit 0 with a note instead of an error when no run of the results recorded convergence counts yet (make lint)")
    args = parser.parse_args(argv)
    try:
        derived = stopped_combinations(args.results_dir)
        known = read_known(args.write or args.check or DEFAULT_FILE)
    except (ValueError, OSError, json.JSONDecodeError) as error:
        if args.skip_if_unrecorded and "recorded convergence counts" in str(error):
            print(f"skipped: {error}")
            return 0
        print(f"error: {error}", file=sys.stderr)
        return 1
    if args.check:
        missing, gone = difference(known.get("combinations", []), derived)
        for name in missing:
            print(f"missing from {args.check.name}: {name}")
        for name in gone:
            print(f"in {args.check.name} but converging in these results: {name}")
        print(f"{args.check.name} differs from {args.results_dir}" if missing or gone else f"OK: {args.check.name} matches {args.results_dir}.")
        return 1 if missing or gone else 0
    if args.write:
        args.write.write_text(render(known, derived), encoding="utf-8")
        print(f"wrote {len(derived)} combination(s) to {args.write}")
        return 0
    print(json.dumps(derived, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
