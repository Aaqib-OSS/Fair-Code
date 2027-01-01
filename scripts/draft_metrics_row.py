#!/usr/bin/env python3
"""Print the next weekly row for METRICS.md from GitHub (#1242).

Each sweep adds a row (stars, forks, watching, contributors, issues closed) typed by hand, and
`check_traction.py --live` can only say afterwards that the numbers are stale. This reads the live figures from
GitHub (the same ones `check_traction.py --live` compares), counts the issues closed since the Monday of the ISO week,
and carries the cells GitHub cannot supply (social views, countries, code audits) over from the newest row:

    python3 scripts/draft_metrics_row.py                    # row for today's ISO week, from gh
    python3 scripts/draft_metrics_row.py --date 2026-11-03  # row for the week containing that date
    python3 scripts/draft_metrics_row.py --live-data FILE   # FILE: {"stars", "forks", "watching", "contributors", "issues_closed"}
    python3 scripts/draft_metrics_row.py --note             # also print a draft sweep note: closed issues, figure changes, new people
    python3 scripts/draft_metrics_row.py --update           # refresh the newest row when it is already this week's (with --apply: in place)
    python3 scripts/draft_metrics_row.py --apply            # also write the row and the figures into METRICS.md, README.md and ROADMAP.md
    python3 scripts/draft_metrics_row.py --row 2026-W47 --update  # refresh an EARLIER week's row (today's figures, issues closed over that week; with --apply: that row only; #1359, #1368)
    python3 scripts/draft_metrics_row.py --row 2026-W47 --only-issues-closed --apply  # fix only that week's Issues Closed cell (#1385)
    python3 scripts/draft_metrics_row.py --fill-gap       # also add the rows of weeks skipped since the newest row (a note says which, #1401)
    python3 scripts/draft_metrics_row.py --pending-closes   # also count the open issues the commits ahead of the base close on merge

A sweep row's Issues Closed is what is already closed this week plus what the sweep's commits close when they merge, so
`--pending-closes` adds the still-open issues named by `Closes #N` in the commits ahead of the base branch (a saved
--live-data file can carry the number as "pending_closes").

It prints one line and changes nothing; paste it under the last row of the weekly table, then update the figures in
README.md and ROADMAP.md and the badges. If the newest row is already for that week it says so and exits 1.
"""
from __future__ import annotations

import argparse
import datetime
import importlib
import json
import re
import shutil
import sys
from pathlib import Path

if __package__:                         # imported as scripts.<name> (tests, python -m) or run as a script (scripts/ is sys.path[0])
    from .ghcall import set_compare_search, set_metrics_timezone, closed_issue_count, closed_issues, issue_states
else:
    import os as _os
    import sys as _sys
    _sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
    from ghcall import set_compare_search, set_metrics_timezone, closed_issue_count, closed_issues, issue_states

ROOT = Path(__file__).resolve().parent.parent
HEADER = "| Week | Stars | Forks | Watching | Contributors | Social Views | Countries | Issues Closed | Code Audits |"
ROW = re.compile(r"^\|\s*\d{4}-W\d+\s*\|.*\|\s*$", re.M)


def iso_week(day: datetime.date) -> str:
    year, week, _ = day.isocalendar()
    return f"{year}-W{week:02d}"


def week_start(day: datetime.date) -> datetime.date:
    return day - datetime.timedelta(days=day.weekday())


def latest_row(text: str, back: int = 0) -> list[str]:
    """The cells of the newest weekly row (`back` rows earlier with back > 0)."""
    rows = ROW.findall(text)
    if len(rows) <= back:
        raise ValueError("METRICS.md has no weekly row" if not rows else f"METRICS.md has no weekly row {back} before the newest")
    return [cell.strip() for cell in rows[-1 - back].strip().strip("|").split("|")]


def build_row(previous: list[str], live: dict, day: datetime.date, update: bool = False) -> str:
    """The next row: GitHub's figures for stars, forks, watching, contributors and issues closed, the rest carried over.
    With `update` the newest row may already be for this week: it is rebuilt from its own hand-written cells (#1286)."""
    week = iso_week(day)
    if previous[0] == week and not update:
        raise ValueError(f"the newest row is already for {week} (use --update to refresh it)")
    if update and previous[0] != week:
        raise ValueError(f"the newest row is for {previous[0]}, not {week}: drop --update to add this week's row")
    closed = live["issues_closed"] + live.get("pending_closes", 0)
    cells = [week, str(live["stars"]), str(live["forks"]), str(live["watching"]), str(live["contributors"]),
             previous[5], previous[6], str(closed), previous[8]]
    return "| " + " | ".join(cells) + " |"


def skipped_weeks(newest: str, week: str) -> list[str]:
    """The ISO weeks strictly between the newest row's week and `week` (#1401), oldest first; empty when `week` follows it directly, is the
    same week or is earlier. Works across a year boundary (2026-W53 is followed by 2027-W01)."""
    first, last = week_range(newest)[0], week_range(week)[0]
    return [iso_week(first + datetime.timedelta(weeks=n)) for n in range(1, (last - first).days // 7)]


CARRIED_MARK = "*"
LEGEND = "- A figure marked `*` is carried over from the previous row: GitHub cannot give past stars, forks, watching or contributors (#1414)"


def gap_rows(previous: list[str], weeks: list[str], count_for) -> list[str]:
    """One row per skipped week: the newest row's stars, forks, watching and contributors carried over (GitHub cannot give past values) and marked
    with `*` so nobody reads them as measured (#1414), the other hand-written cells as they are, and `count_for(week)` as that week's Issues
    Closed, which is counted and not marked (#1401). A figure that is already marked is not marked twice."""
    carried = [cell.rstrip(CARRIED_MARK) + CARRIED_MARK for cell in previous[1:5]]
    return ["| " + " | ".join([week, *carried, *previous[5:7], str(count_for(week)), previous[8]]) + " |" for week in weeks]


def ensure_legend(text: str) -> str:
    """Add the line explaining the `*` mark to the METRICS legend (after the `Issues closed =` bullet) when it is not there yet."""
    if LEGEND in text:
        return text
    found = re.search(r"^- Issues closed = [^\n]*$", text, re.MULTILINE)
    return text[:found.end()] + "\n" + LEGEND + text[found.end():] if found else text


def find_row(text: str, week: str) -> list[str]:
    """The cells of the weekly row for ISO week `week` (`2026-W47`), or an error naming the weeks the table has (#1359)."""
    rows = [[cell.strip() for cell in row.strip().strip("|").split("|")] for row in ROW.findall(text)]
    found = next((cells for cells in rows if cells[0] == week), None)
    if found is None:
        raise ValueError(f"METRICS.md has no row for {week}; the weeks are {', '.join(cells[0] for cells in rows[-5:])}")
    return found


def week_range(week: str) -> tuple[datetime.date, datetime.date]:
    """(Monday, Sunday) of ISO week `week` such as `2026-W47`."""
    found = re.fullmatch(r"(\d{4})-W(\d{2})", week)
    if not found:
        raise ValueError(f"{week!r} is not a week like 2026-W47")
    try:
        monday = datetime.date.fromisocalendar(int(found.group(1)), int(found.group(2)), 1)
    except ValueError:
        raise ValueError(f"{week!r} is not a week of that year") from None
    return monday, monday + datetime.timedelta(days=6)


def refresh_earlier_row(text: str, week: str, live: dict) -> tuple[str, str]:
    """(new METRICS text, the new row) with the row for `week`, an earlier week than the newest, rebuilt from `live`: GitHub's current
    stars, forks, watching and contributors and `issues_closed` counted over that week (#1359). The other cells of the row stay; no
    other row, badge or table changes. The newest week is refused: `--update` without `--row` refreshes that one."""
    week_range(week)
    cells = find_row(text, week)
    if latest_row(text)[0] == week:
        raise ValueError(f"{week} is the newest row: use --update without --row to refresh it")
    row = "| " + " | ".join([week, str(live["stars"]), str(live["forks"]), str(live["watching"]), str(live["contributors"]),
                            cells[5], cells[6], str(live["issues_closed"]), cells[8]]) + " |"
    old = next(m for m in ROW.finditer(text) if m.group(0).strip().strip("|").split("|")[0].strip() == week)
    return text[:old.start()] + row + text[old.end():], row


def refresh_issues_closed_only(text: str, week: str, count: int) -> tuple[str, str]:
    """(new METRICS text, the new row) with only the Issues Closed cell of the earlier week `week` set to `count` (#1385); every other cell,
    row, badge and table stays exactly as it is. The newest week and an unknown or malformed week are refused, as in refresh_earlier_row."""
    week_range(week)
    cells = find_row(text, week)
    if latest_row(text)[0] == week:
        raise ValueError(f"{week} is the newest row: use --update without --row to refresh it")
    row = "| " + " | ".join([*cells[:7], str(count), cells[8]]) + " |"
    old = next(m for m in ROW.finditer(text) if m.group(0).strip().strip("|").split("|")[0].strip() == week)
    return text[:old.start()] + row + text[old.end():], row


def fetch_issues_closed(since: datetime.date, repo: str, until: datetime.date | None = None) -> int | None:
    """Issues closed from `since` (to `until` inclusive when given), counted from the issue list with the search as the fallback (#1394);
    a disagreement between the two is noted on stderr."""
    count, note = closed_issue_count(since.isoformat(), until.isoformat() if until else None, repo)
    if note:
        print(note, file=sys.stderr)
    return count


FIGURE_ROWS = {"stars": "GitHub Stars", "forks": "Forks", "watching": "Watching"}
BADGES = {"stars": "Stars", "contributors": "Contributors", "forks": "Forks", "watching": "Watching"}
TARGET_ROWS = {"stars": "Stars", "forks": "Forks", "watching": "Watching", "contributors": "Contributors"}


def _sub_once(text: str, pattern: str, replacement: str, what: str) -> str:
    text, count = re.subn(pattern, replacement, text, count=1, flags=re.MULTILINE)
    if count != 1:
        raise ValueError(f"could not find {what}")
    return text


def apply_figures(root: Path, live: dict, row: str, replace: bool = False, before: list[str] | None = None) -> list[Path]:
    """Write the new weekly `row` and the live stars, forks, watching and contributors into every place they are typed:
    the README traction table (External Contributors is one below the total), the ROADMAP Current traction row, the
    METRICS badges, its targets table and the weekly table (#1252). The cells check_traction.py reads are the ones
    changed, so `check_traction.py --live` passes afterwards; nothing else is touched. Returns the files rewritten."""
    texts = {name: (root / name).read_text(encoding="utf-8") for name in ("README.md", "ROADMAP.md", "METRICS.md")}

    readme = texts["README.md"]
    for figure, label in FIGURE_ROWS.items():
        readme = _sub_once(readme, rf"^(\|\s*{re.escape(label)}\s*\|\s*)\d+(\s*\|)", rf"\g<1>{live[figure]}\g<2>", f"the README {label} row")
    readme = _sub_once(readme, r"^(\|\s*External Contributors\s*\|\s*)\d+(\s*\|)", rf"\g<1>{live['contributors'] - 1}\g<2>",
                       "the README External Contributors row")
    texts["README.md"] = readme

    roadmap_lines = texts["ROADMAP.md"].splitlines(keepends=True)
    header = next((i for i, line in enumerate(roadmap_lines) if line.startswith("| Stars | Contributors | Forks | Watching |")), None)
    data = next((i for i in range(header + 1, header + 4) if re.search(r"\d", roadmap_lines[i]) and roadmap_lines[i].startswith("|")), None) \
        if header is not None else None
    if data is None:
        raise ValueError("could not find the ROADMAP Current traction row")
    cells = roadmap_lines[data].rstrip("\n").strip().strip("|").split("|")
    for index, figure in enumerate(("stars", "contributors", "forks", "watching")):
        cells[index] = f" {live[figure]} "
    roadmap_lines[data] = "|" + "|".join(cells) + "|\n"
    texts["ROADMAP.md"] = "".join(roadmap_lines)

    metrics = texts["METRICS.md"]
    for figure, name in BADGES.items():
        metrics = _sub_once(metrics, rf"(img\.shields\.io/badge/{name}-)\d+(-)", rf"\g<1>{live[figure]}\g<2>", f"the METRICS {name} badge")
    for figure, name in TARGET_ROWS.items():
        metrics = _sub_once(metrics, rf"^(\|\s*{name}\s*\|\s*)\d+(\s*\|)", rf"\g<1>{live[figure]}\g<2>", f"the METRICS targets {name} row")
    # the targets table's Issues closed row follows the new weekly row: "N (this week, since <Monday>)" (#1273)
    cells = [cell.strip() for cell in row.strip().strip("|").split("|")]
    year, week = cells[0].split("-W")
    monday = datetime.date.fromisocalendar(int(year), int(week), 1)
    metrics = _sub_once(metrics, r"^(\|\s*Issues closed\s*\|\s*)[^|]*?(\s*\|)",
                        rf"\g<1>{cells[7]} (this week, since {monday.isoformat()})\g<2>", "the METRICS targets Issues closed row")
    rows = list(ROW.finditer(metrics))
    if not rows:
        raise ValueError("METRICS.md has no weekly row to append after")
    if replace:                         # refresh the newest row in place (--update) instead of appending a new week
        metrics = metrics[:rows[-1].start()] + row + metrics[rows[-1].end():]
    else:
        metrics = metrics[:rows[-1].end()] + "".join("\n" + extra for extra in before or []) + "\n" + row + metrics[rows[-1].end():]
    texts["METRICS.md"] = ensure_legend(metrics) if before else metrics         # rows with a `*` need their legend (#1414)

    changed = []
    for name, text in texts.items():
        if text != (root / name).read_text(encoding="utf-8"):
            (root / name).write_text(text, encoding="utf-8")
            changed.append(root / name)
    return changed


def draft_note(
    week: str,
    since: datetime.date,
    previous: list[str],
    live: dict,
    closed: list[dict],
    pending: list[str],
    pending_issues: list[dict] | None = None
) -> str:
    """A starting sweep note (a markdown quote line): the issues closed since `since` as `title (#N)` items, how the figures
    moved against the previous row and who merged after the contributors snapshot (#1262). It is a draft to edit."""

    issue_items = [
        (issue["number"], f"{issue['title']} (#{issue['number']})")
        for issue in closed
    ]

    for issue in pending_issues or []:
        issue_items.append((
            issue["number"],
            f"{issue['title']} (#{issue['number']}, closing on merge)"
        ))

    items = "; ".join(item for _, item in sorted(issue_items))

    moves = []
    for name, cell, now in (
        ("stars", previous[1].rstrip(CARRIED_MARK), live["stars"]),
        ("forks", previous[2].rstrip(CARRIED_MARK), live["forks"]),
        ("watching", previous[3].rstrip(CARRIED_MARK), live["watching"]),
        ("contributors", previous[4].rstrip(CARRIED_MARK), live["contributors"])
    ):
        moves.append(
            f"{name} `{cell} → {now}`"
            if str(now) != cell
            else f"{name} unchanged at {now}"
        )

    people = [
        line.split(":")[0]
        for line in pending
        if line and not line.startswith(" ")
    ]

    note = (
        f"> **{week} - DRAFT, {len(closed)} issue(s) closed since {since.isoformat()}:** "
        + (items if items else "none yet")
        + ". Figures: "
        + ", ".join(moves)
        + "."
    )

    if people:
        note += (
            " Merged after the CONTRIBUTORS.md snapshot: "
            + ", ".join(f"@{name}" for name in people)
            + "."
        )

    return note


def fetch_closed_issues(since: datetime.date, repo: str) -> list[dict] | None:
    """`{number, title}` of the issues closed since `since`, from the same issue list the Issues Closed count uses (#1404), so the sweep note
    and the row cannot name different sets."""
    listed = closed_issues(since.isoformat(), None, repo)
    return None if listed is None else [{"number": item["number"], "title": item["title"]} for item in listed]


def fetch_open_among(numbers, repo: str) -> int | None:
    """How many of the issues `numbers` are still open (an already closed one is in the closed count), or None on failure. One query for
    all of them (#1405)."""
    states = issue_states(numbers, repo)
    return None if states is None else sum(1 for info in states.values() if info["state"] == "OPEN")


def fetch_open_issues(numbers, repo: str) -> list[dict] | None:
    """The number and title of those of `numbers` that are still open, by number, or None on failure (one query, #1405)."""
    states = issue_states(numbers, repo)
    if states is None:
        return None
    return [{"number": number, "title": info["title"]} for number, info in sorted(states.items()) if info["state"] == "OPEN"]


MAX_WEEKS_BACK = 4      # --row refuses an older week unless --force-current-figures is given (#1368)


def current_figures_note(week: str) -> str:
    return (f"note: stars, forks, watching and contributors are today's figures, not {week}'s (GitHub cannot give past values); "
            "only the issues closed were counted over that week")


def refresh_issues_closed(args) -> int:
    """`--row WEEK --only-issues-closed [--apply]` (#1385): print or rewrite only that week's Issues Closed cell, counted over the week."""
    try:
        monday, sunday = week_range(args.row)
        if args.live_data:
            count = json.loads(Path(args.live_data).read_text(encoding="utf-8")).get("issues_closed")
        else:
            if str(ROOT) not in sys.path:
                sys.path.insert(0, str(ROOT))
            traction = importlib.import_module("scripts.check_traction")
            count = fetch_issues_closed(monday, traction.REPO, sunday) if shutil.which("gh") else None
        if type(count) is not int:
            print("error: needs the GitHub CLI (gh) signed in and online, or --live-data FILE with an integer issues_closed", file=sys.stderr)
            return 2
        text, row = refresh_issues_closed_only(args.file.read_text(encoding="utf-8"), args.row, count)
    except ValueError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    print(row)
    print(f"note: only the Issues Closed cell of {args.row} was changed (counted over that week); stars, forks, watching and contributors are as they were",
          file=sys.stderr)
    if args.apply:
        args.file.write_text(text, encoding="utf-8")
        print(f"updated: {args.file.name}", file=sys.stderr)
    return 0


def refresh_row(args) -> int:
    """`--row WEEK --update [--apply]` (#1359): print or rewrite the row of an earlier week and nothing else."""
    if args.note or args.pending_closes or not (args.update or args.only_issues_closed):
        print("error: --row goes with --update or --only-issues-closed (and --apply) only", file=sys.stderr)
        return 1
    if args.only_issues_closed and args.update:
        print("error: --only-issues-closed and --update are alternatives: the first changes one cell, the second the whole row", file=sys.stderr)
        return 1
    if args.only_issues_closed:
        return refresh_issues_closed(args)
    try:
        monday, sunday = week_range(args.row)
        weeks_back = (week_start(args.date or datetime.date.today()) - monday).days // 7
        if weeks_back > MAX_WEEKS_BACK and not args.force_current_figures:
            raise ValueError(f"{args.row} is {weeks_back} weeks back and today's stars, forks, watching and contributors would be written "
                             f"into it; pass --force-current-figures if that is what you want")
        if args.live_data:
            live = json.loads(Path(args.live_data).read_text(encoding="utf-8"))
        else:
            if str(ROOT) not in sys.path:
                sys.path.insert(0, str(ROOT))
            traction = importlib.import_module("scripts.check_traction")
            live = traction.fetch_live() if shutil.which("gh") else None
            closed = fetch_issues_closed(monday, traction.REPO, sunday) if live is not None else None
            if live is None or closed is None:
                print("error: needs the GitHub CLI (gh) signed in and online, or --live-data FILE", file=sys.stderr)
                return 2
            live["issues_closed"] = closed
        text, row = refresh_earlier_row(args.file.read_text(encoding="utf-8"), args.row, live)
    except ValueError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    print(row)
    print(current_figures_note(args.row), file=sys.stderr)          # stderr, so the row on stdout stays clean to pipe
    if args.apply:
        args.file.write_text(text, encoding="utf-8")
        print(f"updated: {args.file.name}", file=sys.stderr)
    return 0


def gap_count(args, live: dict, week: str) -> int:
    """Issues closed in the skipped `week`: from `gap_issues_closed` of a --live-data file, else counted from GitHub (#1401)."""
    saved = live.get("gap_issues_closed")
    if isinstance(saved, dict) and type(saved.get(week)) is int:
        return saved[week]
    monday, sunday = week_range(week)
    traction = importlib.import_module("scripts.check_traction")
    count = fetch_issues_closed(monday, traction.REPO, sunday)
    if count is None:
        raise ValueError(f"could not count the issues closed in {week}; pass gap_issues_closed in --live-data")
    return count


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--file", type=Path, default=ROOT / "METRICS.md")
    parser.add_argument("--date", type=datetime.date.fromisoformat, default=None, help="any date in the week (default: today)")
    parser.add_argument("--live-data", metavar="FILE", help="GitHub's figures as JSON instead of asking gh")
    parser.add_argument("--pending-closes", action="store_true",
                        help="add the open issues the commits ahead of the base branch close on merge to Issues Closed")
    parser.add_argument("--note", action="store_true",
                        help="also print a draft sweep note (closed issues, figure changes, people merged since the snapshot)")
    parser.add_argument("--update", action="store_true",
                        help="refresh the newest row when it is already for this week (instead of refusing), with --apply in place")
    parser.add_argument("--row", metavar="WEEK",
                        help="with --update: refresh the row of an earlier ISO week such as 2026-W47. CAUTION: stars, forks, watching and contributors "
                             "are today's figures, not that week's (GitHub cannot give past values); only the issues closed are counted over "
                             "the week. With --apply only that row is rewritten")
    parser.add_argument("--only-issues-closed", action="store_true",
                        help="with --row (instead of --update): rewrite only that week's Issues Closed cell, counted over the week; "
                             "needs no live figures and any week back is allowed")
    parser.add_argument("--force-current-figures", action="store_true",
                        help=f"with --row: allow a week more than {MAX_WEEKS_BACK} weeks back, whose row then gets today's stars, forks, "
                             "watching and contributors")
    parser.add_argument("--fill-gap", action="store_true",
                        help="when the new row is more than one week after the newest, also add a row for each skipped week "
                             "(the newest row's cells carried over, the issues closed counted over that week)")
    parser.add_argument("--compare-search", action="store_true", help="also ask the search API for each week's closed issues and note a disagreement with the issue list (off by default, #1422)")
    parser.add_argument("--tz", metavar="ZONE", help="timezone whose midnights separate the days of the weekly issue counts (default UTC, or FAIRCODE_METRICS_TZ; #1413)")
    parser.add_argument("--apply", action="store_true",
                        help="also write the row and the figures into METRICS.md, README.md and ROADMAP.md (next to --file)")
    args = parser.parse_args(argv)
    set_compare_search(args.compare_search)
    if args.tz:
        try:
            set_metrics_timezone(args.tz)
        except ValueError as error:
            parser.error(str(error))
    day = args.date or datetime.date.today()
    if args.row is not None:
        return refresh_row(args)

    if args.live_data:
        live = json.loads(Path(args.live_data).read_text(encoding="utf-8"))
    else:
        if not (sys.path and str(ROOT) in sys.path):
            sys.path.insert(0, str(ROOT))
        traction = importlib.import_module("scripts.check_traction")
        live = traction.fetch_live() if shutil.which("gh") else None
        if live is None:
            print("error: needs the GitHub CLI (gh) signed in and online, or --live-data FILE", file=sys.stderr)
            return 2
        closed = fetch_issues_closed(week_start(day), traction.REPO)
        if closed is None:
            print("error: could not count the issues closed this week", file=sys.stderr)
            return 2
        live["issues_closed"] = closed
        if args.pending_closes:
            refs = importlib.import_module("scripts.check_issue_refs")
            numbers = refs.local_commits_close()

            pending = fetch_open_among(numbers, traction.REPO)

            if pending is None:
                print("error: could not look up the issues the local commits close", file=sys.stderr)
                return 2

            live["pending_closes"] = pending

            if args.note:
                pending_issues = fetch_open_issues(numbers, traction.REPO)

                if pending_issues is None:
                    print("error: could not fetch the pending issue details", file=sys.stderr)
                    return 2

                live["pending_issues"] = pending_issues
    try:
        metrics_text = args.file.read_text(encoding="utf-8")
        previous = latest_row(metrics_text)
        row = build_row(previous, live, day, update=args.update)
        skipped = [] if args.update else skipped_weeks(previous[0], iso_week(day))
        extra_rows = []
        if skipped and args.fill_gap:
            extra_rows = gap_rows(previous, skipped, lambda week: gap_count(args, live, week))
        elif skipped:
            print(f"note: no row for {', '.join(skipped)} (the newest row is {previous[0]}); --fill-gap adds them", file=sys.stderr)
        if args.update:                 # the note compares with the week before the one being refreshed
            previous = latest_row(metrics_text, back=1)
        for extra in extra_rows:
            print(extra)
        print(row)
        if args.note:
            if not args.live_data:
                contributors = importlib.import_module("scripts.check_contributors")
                prs = contributors.fetch_prs()
                text = (ROOT / "CONTRIBUTORS.md").read_text(encoding="utf-8")
                entries, through = contributors.parse(text)
                live["pending"] = contributors.pending(entries, prs, through) if prs is not None else []
                live["closed_issues"] = fetch_closed_issues(week_start(day), traction.REPO) or []
            print()
            print(
                draft_note(
                    iso_week(day),
                    week_start(day),
                    previous,
                    live,
                    live.get("closed_issues", []),
                    live.get("pending", []),
                    live.get("pending_issues", [])
                )
            )
        if args.apply:
            changed = apply_figures(args.file.parent, live, row, replace=args.update, before=extra_rows)
            print("updated: " + ", ".join(path.name for path in changed), file=sys.stderr)
    except ValueError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
