#!/usr/bin/env python3
"""Checks that the traction figures agree across README.md, ROADMAP.md and METRICS.md (#1097).

The same numbers (stars, forks, contributors, watching, social reach, countries, audits) are typed by
hand in the README's Traction table, the ROADMAP's "Current traction" row, METRICS.md's badges and the
newest row of its weekly table. When one is edited without the others they drift. This reads each
figure from each place and fails, naming the files and the values, when two of them disagree. It also
checks that the README's "Show N completed items" count equals the number of `- [x]` lines inside that
section. It compares the files with each other, never with GitHub, so it works offline. The explainer
count has its own checker, scripts/check_explainer_count.py.

    python3 scripts/check_traction.py
    python3 scripts/check_traction.py --live-data F       # F may also carry previous_issues_closed, the count for the week before the newest row (#1376)
    python3 scripts/check_traction.py --live              # compare live figures, including Issues Closed for the latest ISO week
    python3 scripts/check_traction.py --live --skip-figure issues_closed   # leave Issues Closed out (the push-triggered run)
    python3 scripts/check_traction.py --live-data FILE    # same, from saved GitHub figures including issues_closed

Exit code: 0 = everything agrees, 1 = at least one disagreement or a figure that could not be found.

The files can all agree and still be stale (stars were 52 in all three while GitHub said 53), so --live reads
stars, forks, watchers (subscribers), contributors without bots, and Issues Closed for the latest ISO week from `gh api` and names every place whose
figure differs. It is off by default, so `make lint` and a pull request never depend on the network; the weekly
traction workflow runs it. The social reach, countries and audits figures have no GitHub source and are not
compared. Contributors count everyone the contributors API lists who is not a bot, owner included, matching
ROADMAP.md and METRICS.md.

The README table calls its contributor figure "External Contributors", which excludes the repository
owner, so it is expected to be exactly one lower than the total used in ROADMAP.md and METRICS.md.
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
from datetime import date, timedelta
from pathlib import Path

if __package__:                         # imported as scripts.<name> (tests, python -m) or run as a script (scripts/ is sys.path[0])
    from .ghcall import set_compare_search, set_metrics_timezone, closed_issue_count, closed_issue_counts, run_gh
else:
    import os as _os
    import sys as _sys
    _sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
    from ghcall import set_compare_search, set_metrics_timezone, closed_issue_count, closed_issue_counts, run_gh

ROOT = Path(__file__).resolve().parent.parent
REPO = "yakew7/Fair-Code"
LIVE_FIGURES = ("stars", "forks", "watching", "contributors", "issues_closed")

FIGURES = ("stars", "contributors", "forks", "watching", "social", "countries", "audits")

# README row label -> figure; the contributors row is offset by the owner (see the module docstring).
README_ROWS = {
    "GitHub Stars": "stars",
    "External Contributors": "contributors",
    "Forks": "forks",
    "Watching": "watching",
    "Combined Social Reach (Instagram + LinkedIn)": "social",
    "Countries Reached (Website Visitors)": "countries",
    "Code Audits Published": "audits",
}
README_OFFSETS = {"contributors": -1}

ROADMAP_HEADER = "| Stars | Contributors | Forks | Watching | Social Reach | Countries | Audits |"
ROADMAP_COLUMNS = ("stars", "contributors", "forks", "watching", "social", "countries", "audits")

METRICS_BADGES = {"Stars": "stars", "Contributors": "contributors", "Forks": "forks",
                  "Watching": "watching", "Countries": "countries"}
# | Week | Stars | Forks | Watching | Contributors | Social Views | Countries | Issues Closed | Code Audits |
METRICS_ROW_COLUMNS = {1: "stars", 2: "forks", 3: "watching", 4: "contributors", 5: "social",
                       6: "countries", 7: "issues_closed", 8: "audits"}

# Observations are (figure, where, value), value being the number as written, e.g. "30K+" or "51".
Observation = tuple[str, str, str]


def _clean(cell: str) -> str:
    """A table cell without markdown noise or a trailing " total"."""
    return re.sub(r"\s+total$", "", cell.replace("*", "").replace("`", "").strip())


def _number(value: str) -> int | None:
    return int(value) if value.isdigit() else None


def readme_observations(text: str) -> tuple[list[Observation], list[str]]:
    found, problems = [], []
    for label, figure in README_ROWS.items():
        m = re.search(r"^\|\s*" + re.escape(label) + r"\s*\|\s*([^|\n]+?)\s*\|", text, re.M)
        if not m:
            problems.append(f"README.md: no Traction table row for {label!r}")
            continue
        value = _clean(m.group(1))
        offset = README_OFFSETS.get(figure)
        number = _number(value)
        if offset and number is not None:
            value = str(number - offset)
        found.append((figure, f"README.md ({label})", value))
    return found, problems


def roadmap_observations(text: str) -> tuple[list[Observation], list[str]]:
    lines = text.splitlines()
    for i, line in enumerate(lines):
        if line.startswith(ROADMAP_HEADER):
            for row in lines[i + 1:i + 4]:
                if row.startswith("|") and re.search(r"\d", row):
                    cells = [_clean(c) for c in row.strip().strip("|").split("|")]
                    return [(fig, f"ROADMAP.md (Current traction, {fig})", cells[idx])
                            for idx, fig in enumerate(ROADMAP_COLUMNS) if idx < len(cells)], []
            break
    return [], ["ROADMAP.md: no 'Current traction' table found"]


def metrics_observations(text: str) -> tuple[list[Observation], list[str]]:
    found, problems = [], []
    for name, figure in METRICS_BADGES.items():
        m = re.search(r"img\.shields\.io/badge/" + name + r"-([^-?]+)-", text)
        if m:
            found.append((figure, f"METRICS.md (badge {name})", _clean(m.group(1).replace("%2B", "+"))))
        else:
            problems.append(f"METRICS.md: no {name} badge")
    rows = [ln for ln in text.splitlines() if re.match(r"\|\s*\d{4}-W\d+", ln)]
    if not rows:
        problems.append("METRICS.md: no weekly row found")
    else:
        row = rows[-1]
        cells = [_clean(c) for c in row.strip().strip("|").split("|")]
        week = cells[0]
        for idx, figure in METRICS_ROW_COLUMNS.items():
            if idx < len(cells) and cells[idx] not in ("-", ""):
                found.append((figure, f"METRICS.md (latest weekly row, {week})", cells[idx].rstrip("*")))      # `75*` is a carried-over figure (#1414)
    return found, problems


def latest_metrics_week(text: str) -> str | None:
    """The ISO year-week on the newest weekly row, or None when no row exists."""
    rows = [line for line in text.splitlines() if re.match(r"\|\s*\d{4}-W\d+", line)]
    if not rows:
        return None
    cells = [_clean(cell) for cell in rows[-1].strip().strip("|").split("|")]
    return cells[0] if cells else None


def previous_metrics_row(text: str) -> tuple[str, int] | None:
    """(week, Issues Closed) of the weekly row before the newest one (#1376), or None when there is only one row or its Issues Closed
    is not a plain number. An earlier week is over, so GitHub's count for it no longer moves, unlike the newest row's."""
    rows = [line for line in text.splitlines() if re.match(r"\|\s*\d{4}-W\d+", line)]
    if len(rows) < 2:
        return None
    cells = [_clean(cell) for cell in rows[-2].strip().strip("|").split("|")]
    column = next(idx for idx, figure in METRICS_ROW_COLUMNS.items() if figure == "issues_closed")
    count = _number(cells[column]) if column < len(cells) else None
    return (cells[0], count) if count is not None else None


PREFETCHED: dict[tuple[str, str], int | None] = {}     # counts of both weeks fetched in one pass by `prefetch_issue_counts` (#1410)


def prefetch_issue_counts(weeks: list[tuple[str, str]], repo: str = REPO) -> None:
    """Count several weeks' closed issues in one walk of the issue list and keep the answers for `fetch_issues_closed`; the notes go to stderr."""
    PREFETCHED.clear()
    if not weeks or shutil.which("gh") is None:
        return
    counts, notes = closed_issue_counts(list(weeks), repo)
    PREFETCHED.update(counts)
    for note in notes:
        print(note, file=sys.stderr)


def fetch_issues_closed(week_bounds: tuple[str, str], repo: str = REPO) -> int | None:
    """How many issues were closed in the inclusive date range, or None when gh is missing or neither the issue list nor the search can be
    read (#1394: the list is counted first, the search is only a fallback, and a disagreement is noted on stderr)."""
    if shutil.which("gh") is None:
        return None
    if tuple(week_bounds) in PREFETCHED:
        return PREFETCHED[tuple(week_bounds)]
    count, note = closed_issue_count(week_bounds[0], week_bounds[1], repo)
    if note:
        print(note, file=sys.stderr)
    return count


def previous_row_differences(text: str, count: int | None) -> list[str]:
    """The message for the previous weekly row's Issues Closed when it differs from GitHub's `count` for that week (#1376), with the
    command that fixes it; empty when they agree, there is no such row, or the count is unknown (a failed call is skipped, not an error)."""
    previous = previous_metrics_row(text)
    if previous is None or count is None or previous[1] == count:
        return []
    week, written = previous
    return [f"issues_closed: METRICS.md (previous weekly row, {week}) says {written}, GitHub says {count}; "
            f"fix it with python3 scripts/draft_metrics_row.py --row {week} --only-issues-closed --apply"]


def iso_week_bounds(week: str) -> tuple[str, str]:
    """Inclusive Monday and Sunday dates for an ISO year-week label."""
    match = re.fullmatch(r"(?P<year>\d{4})-W(?P<week>\d{2})", week)
    if not match:
        raise ValueError(f"METRICS.md: latest week {week!r} is not a valid ISO year-week")
    try:
        monday = date.fromisocalendar(int(match["year"]), int(match["week"]), 1)
    except ValueError as exc:
        raise ValueError(f"METRICS.md: latest week {week!r} is not a valid ISO year-week") from exc
    sunday = monday + timedelta(days=6)
    return monday.isoformat(), sunday.isoformat()


GAP_NOTE_ROWS = 8       # a skipped week is noted only when the row after it is among the newest this many rows (#1411)


def weekly_row_findings(text: str) -> tuple[list[str], list[str]]:
    """(errors, notes) about the order of the weekly METRICS rows (#1411): a duplicated week or a row out of order is an error; a week with no
    row between two of the newest rows is a note, since a week without a sweep may be intended."""
    weeks = [re.match(r"\d{4}-W\d+", cells[0]).group(0) for cells in ([_clean(c) for c in line.strip().strip("|").split("|")]
                                                                      for line in text.splitlines() if re.match(r"\|\s*\d{4}-W\d+", line))
             if cells]                                      # a label may carry a suffix such as `2026-W26 (baseline)`
    errors, notes = [], []
    mondays = []
    for week in weeks:
        try:
            mondays.append(date.fromisoformat(iso_week_bounds(week)[0]))
        except ValueError as exc:
            errors.append(str(exc))
            mondays.append(None)
    for index in range(1, len(weeks)):
        before, now = mondays[index - 1], mondays[index]
        if before is None or now is None:
            continue
        if now == before:
            errors.append(f"METRICS.md: the weekly row {weeks[index]} appears twice")
        elif now < before:
            errors.append(f"METRICS.md: the weekly row {weeks[index]} comes after {weeks[index - 1]}; the rows must be in week order")
        elif (now - before).days > 7 and index >= len(weeks) - GAP_NOTE_ROWS:        # old history is not nagged about
            skipped = [(before + timedelta(weeks=n)).isocalendar() for n in range(1, (now - before).days // 7)]
            names = ", ".join(f"{year}-W{week:02d}" for year, week, _ in skipped)
            notes.append(f"METRICS.md: no weekly row for {names} (between {weeks[index - 1]} and {weeks[index]}); "
                         "add a row for it (`draft_metrics_row.py --fill-gap` does that for weeks skipped before a new row) or say in a note why there is none")
    return errors, notes


def completed_items(text: str) -> tuple[int | None, int | None]:
    """(claimed, counted) for the README's "Show N completed items" section; None if not found."""
    m = re.search(r"Show (\d+) completed items", text)
    if not m:
        return None, None
    end = text.find("</details>", m.end())
    section = text[m.end():end if end != -1 else len(text)]
    return int(m.group(1)), len(re.findall(r"^- \[x\]", section, re.M))


def collect(root: Path = ROOT) -> tuple[list[Observation], list[str], dict[str, str]]:
    """(every figure as written, the problems finding them, the file texts)."""
    texts = {}
    for name in ("README.md", "ROADMAP.md", "METRICS.md"):
        path = root / name
        texts[name] = path.read_text(encoding="utf-8") if path.is_file() else ""
    observations: list[Observation] = []
    problems: list[str] = []
    for found, missing in (readme_observations(texts["README.md"]), roadmap_observations(texts["ROADMAP.md"]),
                           metrics_observations(texts["METRICS.md"])):
        observations += found
        problems += missing
    return observations, problems, texts


def check(root: Path = ROOT) -> list[str]:
    """Every disagreement or missing figure, as one message each (empty when all agree)."""
    observations, problems, texts = collect(root)
    for figure in FIGURES:
        seen = [(where, value) for fig, where, value in observations if fig == figure]
        if len({value for _, value in seen}) > 1:
            detail = "; ".join(f"{where} says {value}" for where, value in seen)
            problems.append(f"{figure} disagree: {detail}")
    problems += weekly_row_findings(texts["METRICS.md"])[0]
    claimed, counted = completed_items(texts["README.md"])
    if claimed is None:
        problems.append("README.md: no 'Show N completed items' summary found")
    elif claimed != counted:
        problems.append(f"README.md: 'Show {claimed} completed items' but the section has {counted} '- [x]' lines")
    return problems


def fetch_live(repo: str = REPO, week_bounds: tuple[str, str] | None = None) -> dict[str, int] | None:
    """Live repository figures and, when requested, closed issues for an inclusive ISO-week date range."""
    if shutil.which("gh") is None:
        return None

    def api(*args: str):
        done = run_gh(["gh", "api", *args])
        if done.returncode != 0 or not done.stdout.strip():
            return None
        try:
            return json.loads(done.stdout)
        except json.JSONDecodeError:
            return None

    info = api(f"repos/{repo}")
    people = api("--paginate", "--slurp", f"repos/{repo}/contributors?per_page=100")
    if not isinstance(info, dict) or not isinstance(people, list):
        return None
    people = [p for page in people for p in (page if isinstance(page, list) else [])]
    live = {"stars": info["stargazers_count"], "forks": info["forks_count"],
            "watching": info["subscribers_count"],
            "contributors": sum(1 for p in people if p.get("type") != "Bot" and not p.get("login", "").endswith("[bot]"))}
    if week_bounds is not None:
        closed = fetch_issues_closed(week_bounds, repo)
        if closed is None:
            return None
        live["issues_closed"] = closed
    return live


def live_differences(observations: list[Observation], live: dict[str, int]) -> list[str]:
    """One message per place whose figure differs from GitHub (a figure written as "30K+" is not numeric and is skipped)."""
    return [f"{figure}: {where} says {value}, GitHub says {live[figure]}"
            for figure, where, value in observations
            if figure in live and _number(value) is not None and int(value) != live[figure]]


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--live", action="store_true", help="also compare live figures, including Issues Closed for the latest METRICS week (needs gh)")
    parser.add_argument("--live-data", metavar="FILE", help="GitHub's figures, including issues_closed, as JSON instead of asking gh (implies --live)")
    parser.add_argument("--compare-search", action="store_true", help="also ask the search API for each week's closed issues and note a disagreement with the issue list (off by default, #1422)")
    parser.add_argument("--tz", metavar="ZONE", help="timezone whose midnights separate the days of the weekly issue counts (default UTC, or FAIRCODE_METRICS_TZ; #1413)")
    parser.add_argument("--skip-figure", action="append", default=[], choices=sorted(LIVE_FIGURES), metavar="NAME",
                        help="leave a figure out of the live comparison (repeatable): issues_closed on a push run, where the "
                             "issues the pushed commits close have not been closed yet")
    args = parser.parse_args(argv or [])
    set_compare_search(args.compare_search)
    if args.tz:
        try:
            set_metrics_timezone(args.tz)
        except ValueError as error:
            parser.error(str(error))
    problems = check()
    for note in weekly_row_findings(collect()[2]["METRICS.md"])[1]:     # informational: a skipped week may be intended (#1411)
        print(f"note: {note}", file=sys.stderr)
    if args.live or args.live_data:
        observations, _, texts = collect()
        observations = [o for o in observations if o[0] not in args.skip_figure]       # also skips the issue search (#1324)
        week_bounds = None
        week = latest_metrics_week(texts["METRICS.md"])
        if week is not None:
            try:
                week_bounds = iso_week_bounds(week)
            except ValueError as exc:
                problems.append(str(exc))
        if args.live_data:
            live = json.loads(Path(args.live_data).read_text(encoding="utf-8"))
            needs_issues_closed = any(figure == "issues_closed" for figure, _, _ in observations)
            if needs_issues_closed and (not isinstance(live, dict) or type(live.get("issues_closed")) is not int):
                print("error: --live-data JSON must include an integer issues_closed count for the latest METRICS week", file=sys.stderr)
                return 2
        else:
            if not any(figure == "issues_closed" for figure, _, _ in observations):
                week_bounds = None
            else:                       # this week's and the previous row's weeks in one walk of the issue list (#1410)
                earlier = previous_metrics_row(texts["METRICS.md"])
                prefetch_issue_counts([bounds for bounds in (week_bounds, iso_week_bounds(earlier[0]) if earlier else None) if bounds])
            live = fetch_live(week_bounds=week_bounds)
        if live is None:
            print("error: --live could not fetch GitHub figures; check that gh is installed, signed in and online, and that search results are complete", file=sys.stderr)
            return 2
        problems += live_differences(observations, live)
        if any(figure == "issues_closed" for figure, _, _ in observations):       # the previous row too, unless issues_closed is skipped (#1376)
            previous = previous_metrics_row(texts["METRICS.md"])
            if previous is not None:
                count = live.get("previous_issues_closed") if args.live_data else fetch_issues_closed(iso_week_bounds(previous[0]))
                if count is None and not args.live_data:
                    print(f"note: could not count the issues closed in {previous[0]}; its row was not compared", file=sys.stderr)
                problems += previous_row_differences(texts["METRICS.md"], count if type(count) is int else None)
    if problems:
        print("Traction figures are out of step:", file=sys.stderr)
        for problem in problems:
            print(f"  - {problem}", file=sys.stderr)
        return 1
    print("Traction figures agree across README.md, ROADMAP.md and METRICS.md"
          + (" and with GitHub." if args.live or args.live_data else "."))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
