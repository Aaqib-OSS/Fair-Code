"""One way to run a `gh` command with a timeout (#1266).

The weekly checks and the report scripts call the GitHub CLI. A stalled connection used to hold the job until the
workflow's ten-minute limit, and a local `make traction-live` hung without a message. `run_gh` gives every call a
timeout and turns a timeout into the same failed result an offline `gh` gives (return code 124, like `timeout(1)`),
so each caller's existing "gh failed" path handles it, after one note on stderr saying what stalled.
"""
from __future__ import annotations

import subprocess
import sys
import os

GH_TIMEOUT = 60.0
def get_gh_timeout():
    value = os.getenv("FAIRCODE_GH_TIMEOUT")

    if value is None:
        return GH_TIMEOUT

    try:
        timeout = float(value)

        if not 0 < timeout < float("inf"):
            return GH_TIMEOUT

        return timeout

    except ValueError:
        return GH_TIMEOUT

TIMED_OUT = 124


def run_gh(command: list[str], timeout: float | None = None, **kwargs) -> subprocess.CompletedProcess:
    """`subprocess.run(command, capture_output=True, text=True, timeout=...)`; a timeout returns code 124 and empty output."""
    limit = get_gh_timeout() if timeout is None else timeout
    kwargs.setdefault("capture_output", True)
    kwargs.setdefault("text", True)
    try:
        return subprocess.run(command, timeout=limit, **kwargs)
    except subprocess.TimeoutExpired:
        print(f"note: `{' '.join(command[:4])} ...` did not answer within {limit:g} s", file=sys.stderr)
        return subprocess.CompletedProcess(command, TIMED_OUT, stdout="", stderr=f"timed out after {limit:g} s")


SEARCH_DISAGREEMENT = 3      # the search and the issue list may differ by this many before a note says so (#1394)


import datetime as _datetime

METRICS_TZ = os.getenv("FAIRCODE_METRICS_TZ") or "UTC"     # the timezone whose midnights separate the weekly figures' days (#1413)


def set_metrics_timezone(name: str) -> None:
    """Use `name` (an IANA zone such as Asia/Kolkata) for the days of the weekly counts; ValueError for an unknown zone."""
    global METRICS_TZ
    import zoneinfo
    if name.upper() == "UTC":
        METRICS_TZ = "UTC"
        return
    try:
        zoneinfo.ZoneInfo(name)
    except (zoneinfo.ZoneInfoNotFoundError, ValueError, OSError):
        if not zoneinfo.available_timezones():       # Windows and minimal containers have no database unless tzdata is installed (#1423)
            raise ValueError(f"cannot use timezone {name!r}: this Python has no time zone database; run `python3 -m pip install tzdata`") from None
        raise ValueError(f"unknown timezone {name!r} (use an IANA name such as UTC or Asia/Kolkata)") from None
    METRICS_TZ = name


def local_day(timestamp: str) -> str:
    """The ISO date of an ISO-8601 GitHub timestamp (`2026-12-13T06:33:45Z`) in METRICS_TZ, so an issue closed late on a Sunday in India is that
    Sunday's, not Monday's in UTC (#1413). An empty timestamp gives an empty string."""
    if not timestamp:
        return ""
    moment = _datetime.datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
    if METRICS_TZ.upper() == "UTC":                  # the default needs no time zone database (none on Windows without tzdata, #1423)
        return moment.astimezone(_datetime.timezone.utc).date().isoformat()
    from zoneinfo import ZoneInfo
    return moment.astimezone(ZoneInfo(METRICS_TZ)).date().isoformat()


ISSUES_QUERY = ("query($owner:String!,$name:String!,$after:String){repository(owner:$owner,name:$name){"
                "issues(states:CLOSED,first:100,after:$after,orderBy:{field:UPDATED_AT,direction:DESC}){"
                "nodes{number title closedAt updatedAt} pageInfo{hasNextPage endCursor}}}}")
MAX_ISSUE_PAGES = 60         # 6,000 issues updated since the start: far more than any week


def _before(timestamp: str, start: str) -> bool:
    """True when the whole of `timestamp`'s UTC day is more than a day before `start`: nothing closed after it can still fall on `start`."""
    if not timestamp:
        return True
    day = _datetime.date.fromisoformat(timestamp[:10])
    return day < _datetime.date.fromisoformat(start) - _datetime.timedelta(days=1)


def closed_issues(start: str, end: str | None, repo: str, runner=None) -> list[dict] | None:
    """The issues (not pull requests) whose `closedAt` day is in [start, end] (no upper bound with end None) as `{number, title, closedAt}`,
    oldest number first, from the closed issues ordered by update time through GraphQL: complete and immediate, where the REST issue list
    answered nothing and the search is stale (#1394). It stops at the first page that ends before `start`, since an issue is never updated
    before it is closed. None when a call fails or when the walk hits MAX_ISSUE_PAGES before it reaches `start` (with a note on stderr, #1424). The weekly counts and the sweep note both use it, so they cannot disagree (#1404)."""
    import json
    runner = runner or run_gh
    owner, _, name = repo.partition("/")
    nodes: list[dict] = []
    after = None
    for _ in range(MAX_ISSUE_PAGES):
        command = ["gh", "api", "graphql", "-f", f"query={ISSUES_QUERY}", "-F", f"owner={owner}", "-F", f"name={name}"]
        if after:
            command += ["-F", f"after={after}"]
        done = runner(command)
        try:
            page = json.loads(done.stdout)["data"]["repository"]["issues"] if done.returncode == 0 else None
        except (ValueError, KeyError, TypeError):
            page = None
        if page is None:
            return None
        nodes += page["nodes"]
        # the last node's update day, taken a day earlier in UTC so a zone ahead of UTC cannot stop the walk one page early
        if not page["pageInfo"]["hasNextPage"] or not page["nodes"] or _before(page["nodes"][-1]["updatedAt"], start):
            break
        after = page["pageInfo"]["endCursor"]
    else:                   # the page limit ran out with more pages still to read: a partial list would give a count that is too low (#1424)
        print(f"note: the closed issues could not be walked back to {start} within {MAX_ISSUE_PAGES} pages; that count is unknown", file=sys.stderr)
        return None
    chosen = [{"number": n.get("number"), "title": n.get("title"), "closedAt": n["closedAt"]} for n in nodes
              if local_day(n["closedAt"]) >= start and (end is None or local_day(n["closedAt"]) <= end)]
    return sorted(chosen, key=lambda item: item["number"] or 0)


def _count_from_list(start: str, end: str | None, repo: str, runner) -> int | None:
    """How many `closed_issues` there are in the range, or None when the list cannot be read."""
    listed = closed_issues(start, end, repo, runner)
    return None if listed is None else len(listed)


def _count_from_search(start: str, end: str | None, repo: str, runner) -> int | None:
    """The same count from the search API, which is eventually consistent: it answered 2 for a week the list counts as 33 (#1394)."""
    import json
    window = f"closed:{start}..{end}" if end else f"closed:>={start}"
    done = runner(["gh", "api", "--method", "GET", "search/issues", "-f", f"q=repo:{repo} is:issue is:closed {window}"])
    try:
        found = json.loads(done.stdout) if done.returncode == 0 and done.stdout.strip() else None
    except ValueError:
        return None
    if not isinstance(found, dict) or found.get("incomplete_results") is not False or type(found.get("total_count")) is not int:
        return None
    return found["total_count"]


COMPARE_SEARCH = False      # also ask the search API for each range and note a disagreement (`--compare-search`, #1422)


def set_compare_search(value: bool = True) -> None:
    global COMPARE_SEARCH
    COMPARE_SEARCH = bool(value)


def closed_issue_counts(ranges: list[tuple[str, str | None]], repo: str, runner=None,
                        compare_search: bool | None = None) -> tuple[dict[tuple, int | None], list[str]]:
    """`({range: count}, notes)` for several (start, end) ISO date ranges from ONE walk of the closed issues, down to the earliest start (#1410):
    the weekly check needs this week and the previous one, and two walks fetched the same first pages twice. Each count is as in
    `closed_issue_count`; a range the list cannot answer falls back to the search. The search is asked otherwise only with `compare_search`
    (default COMPARE_SEARCH, off): it is the index that answered 2 for a week of 33, so by default it costs no request and prints no
    confusing note (#1422); with it, a disagreement of more than SEARCH_DISAGREEMENT between the two is a note. A count is None when
    neither could be read."""
    runner = runner or run_gh
    compare = COMPARE_SEARCH if compare_search is None else compare_search
    if not ranges:
        return {}, []
    listed = closed_issues(min(start for start, _ in ranges), None, repo, runner)
    counts: dict[tuple, int | None] = {}
    notes: list[str] = []
    for start, end in ranges:
        from_list = None if listed is None else sum(1 for item in listed if local_day(item["closedAt"]) >= start and (end is None or local_day(item["closedAt"]) <= end))
        searched = _count_from_search(start, end, repo, runner) if (from_list is None or compare) else None
        if from_list is None:
            counts[(start, end)] = searched
            continue
        counts[(start, end)] = from_list
        if searched is not None and abs(searched - from_list) > SEARCH_DISAGREEMENT:
            notes.append(f"note: the search API counts {searched} issues closed from {start}" + (f" to {end}" if end else "")
                         + f", the issue list {from_list}; using the list")
    return counts, notes


def closed_issue_count(start: str, end: str | None, repo: str, runner=None,
                       compare_search: bool | None = None) -> tuple[int | None, str | None]:
    """(issues closed from `start` to `end` as ISO dates, note) for the weekly figures (#1394): counted from the issue list, with the search
    API as the fallback when the list cannot be read. When both answer and differ by more than SEARCH_DISAGREEMENT the note says so and the
    list's number is used. The count is None, with no note, when neither could be read. One range of `closed_issue_counts`."""
    counts, notes = closed_issue_counts([(start, end)], repo, runner, compare_search)
    return counts[(start, end)], (notes[0] if notes else None)


ISSUE_STATE_CHUNK = 50       # issues asked about in one GraphQL query (#1405)


def issue_states(numbers, repo: str, runner=None) -> dict[int, dict] | None:
    """`{number: {"state": "OPEN" or "CLOSED", "title": ...}}` for the issue `numbers` from one GraphQL query per ISSUE_STATE_CHUNK of them (an
    alias per number) instead of one call per issue (#1405). A number that is not an issue (a pull request or nothing) is left out. None when
    a call cannot be read; a partial-error answer (gh exits 1 for the unresolved numbers) is read as long as it carries `data`."""
    import json
    runner = runner or run_gh
    owner, _, name = repo.partition("/")
    wanted = sorted(set(numbers))
    found: dict[int, dict] = {}
    for start in range(0, len(wanted), ISSUE_STATE_CHUNK):
        chunk = wanted[start:start + ISSUE_STATE_CHUNK]
        fields = " ".join(f"i{n}: issue(number: {n}) {{ number title state }}" for n in chunk)
        done = runner(["gh", "api", "graphql", "-f", f"query=query($owner:String!,$name:String!){{repository(owner:$owner,name:$name){{{fields}}}}}",
                       "-F", f"owner={owner}", "-F", f"name={name}"])
        try:
            repository = json.loads(done.stdout)["data"]["repository"]
        except (ValueError, KeyError, TypeError):
            return None
        if not isinstance(repository, dict):
            return None
        for node in repository.values():
            if isinstance(node, dict) and "number" in node:
                found[node["number"]] = {"state": node["state"], "title": node["title"]}
    return found
