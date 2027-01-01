"""Counting the issues closed in a week from the issue list, with the search as the fallback (#1394)."""
import importlib
import json
import subprocess

import pytest


ghcall = importlib.import_module("scripts.ghcall")


def _has_zone_database():
    import zoneinfo
    try:
        zoneinfo.ZoneInfo("Asia/Kolkata")
        return True
    except Exception:       # noqa: BLE001 - any failure means the test cannot use real zones
        return False


needs_zones = pytest.mark.skipif(not _has_zone_database(), reason="no IANA time zone database here: pip install tzdata (#1423)")


def page(*closed_days, has_next=False, cursor="c1", updated=None):
    nodes = [{"closedAt": f"{day}T10:00:00Z", "updatedAt": f"{(updated or day)}T10:00:00Z"} for day in closed_days]
    return json.dumps({"data": {"repository": {"issues": {"nodes": nodes, "pageInfo": {"hasNextPage": has_next, "endCursor": cursor}}}}})


def search(total, incomplete=False):
    return json.dumps({"total_count": total, "incomplete_results": incomplete, "items": []})


class Runner:
    """A fake gh: GraphQL pages in order, then one search answer."""

    def __init__(self, pages, searched=None):
        self.pages, self.searched, self.commands = list(pages), searched, []

    def __call__(self, command):
        self.commands.append(command)
        if "graphql" in command:
            reply = self.pages.pop(0)
            return subprocess.CompletedProcess(command, 0 if reply is not None else 1, reply or "", "")
        return subprocess.CompletedProcess(command, 0 if self.searched is not None else 1, self.searched or "", "")


def test_the_list_counts_the_days_in_the_range_and_ignores_the_rest():
    runner = Runner([page("2026-11-23", "2026-11-22", "2026-11-17", "2026-11-16", "2026-11-15")], searched=search(4))
    assert ghcall.closed_issue_count("2026-11-16", "2026-11-22", "o/r", runner) == (3, None)        # both ends inclusive


def test_an_open_ended_range_counts_everything_from_the_start():
    runner = Runner([page("2026-12-13", "2026-11-17", "2026-11-01")], searched=search(2))
    assert ghcall.closed_issue_count("2026-11-16", None, "o/r", runner)[0] == 2


def test_a_search_that_disagrees_by_more_than_three_is_named_and_the_list_wins():
    # the search answered 2 for a week the list counts as 33
    days = ["2026-11-17"] * 33
    count, note = ghcall.closed_issue_count("2026-11-16", "2026-11-22", "o/r", Runner([page(*days)], searched=search(2)), compare_search=True)
    assert count == 33 and note == "note: the search API counts 2 issues closed from 2026-11-16 to 2026-11-22, the issue list 33; using the list"
    count, note = ghcall.closed_issue_count("2026-11-16", "2026-11-22", "o/r", Runner([page(*days)], searched=search(30)), compare_search=True)
    assert (count, note) == (33, None)                                                              # within three: no note
    assert ghcall.closed_issue_count("2026-11-16", None, "o/r", Runner([page(*days)], searched=search(2)), compare_search=True)[1].endswith("2026-11-16, the issue list 33; using the list")


def test_the_pages_are_followed_until_one_ends_before_the_start():
    first = page("2026-11-20", "2026-11-19", has_next=True, cursor="A", updated="2026-11-20")
    second = page("2026-11-18", "2026-11-10", has_next=True, cursor="B", updated="2026-11-10")      # updated before the start: stop here
    third = page("2026-11-17")                                                                      # never requested
    runner = Runner([first, second, third], searched=search(3))
    assert ghcall.closed_issue_count("2026-11-16", "2026-11-22", "o/r", runner)[0] == 3
    graphql = [c for c in runner.commands if "graphql" in c]
    assert len(graphql) == 2 and "after=A" in graphql[1] and "after=A" not in graphql[0]
    assert "owner=o" in graphql[0] and "name=r" in graphql[0] and "orderBy:{field:UPDATED_AT" in " ".join(graphql[0])


def test_a_failed_list_falls_back_to_the_search_and_both_failing_is_none():
    assert ghcall.closed_issue_count("2026-11-16", "2026-11-22", "o/r", Runner([None], searched=search(7))) == (7, None)
    assert ghcall.closed_issue_count("2026-11-16", "2026-11-22", "o/r", Runner(["not json"], searched=search(7, incomplete=True))) == (None, None)
    assert ghcall.closed_issue_count("2026-11-16", "2026-11-22", "o/r", Runner([None], searched=None)) == (None, None)
    assert ghcall.closed_issue_count("2026-11-16", "2026-11-22", "o/r", Runner([json.dumps({"data": None})], searched=None)) == (None, None)


def test_a_failed_search_does_not_stop_the_list_and_the_page_limit_is_bounded(monkeypatch):
    assert ghcall.closed_issue_count("2026-11-16", "2026-11-22", "o/r", Runner([page("2026-11-17")], searched=None)) == (1, None)
    monkeypatch.setattr(ghcall, "MAX_ISSUE_PAGES", 2)
    endless = Runner([page("2026-11-17", has_next=True, cursor=str(i), updated="2026-11-17") for i in range(5)], searched=search(2))
    assert ghcall.closed_issue_count("2026-11-16", "2026-11-22", "o/r", endless)[0] == 2
    assert len([c for c in endless.commands if "graphql" in c]) == 2


def test_the_default_runner_is_run_gh_so_every_call_has_a_timeout(monkeypatch):
    seen = []
    monkeypatch.setattr(ghcall, "run_gh", lambda command: seen.append(command) or subprocess.CompletedProcess(command, 1, "", ""))
    assert ghcall.closed_issue_count("2026-11-16", "2026-11-22", "o/r") == (None, None) and len(seen) == 2


def page_with_titles(*items):
    nodes = [{"number": n, "title": t, "closedAt": f"{day}T10:00:00Z", "updatedAt": f"{day}T10:00:00Z"} for n, t, day in items]
    return json.dumps({"data": {"repository": {"issues": {"nodes": nodes, "pageInfo": {"hasNextPage": False, "endCursor": None}}}}})


def test_closed_issues_returns_number_title_and_day_in_the_range_oldest_number_first():
    # #1404: the sweep note and the count must come from one list
    runner = Runner([page_with_titles((1400, "newer", "2026-11-22"), (1390, "older", "2026-11-17"), (1380, "before", "2026-11-10"))])
    listed = ghcall.closed_issues("2026-11-16", "2026-11-22", "o/r", runner)
    assert [(i["number"], i["title"]) for i in listed] == [(1390, "older"), (1400, "newer")]
    assert listed[0]["closedAt"] == "2026-11-17T10:00:00Z"


def test_the_count_is_the_length_of_the_same_list_and_a_failed_call_is_none():
    items = [(n, f"t{n}", "2026-11-17") for n in range(5)]
    assert ghcall.closed_issue_count("2026-11-16", "2026-11-22", "o/r", Runner([page_with_titles(*items)], searched=search(5))) == (5, None)
    assert ghcall.closed_issues("2026-11-16", None, "o/r", Runner([None])) is None


def states_reply(states):
    """A GraphQL answer for `{number: "OPEN" | "CLOSED" | None}`; None is a number that is not an issue."""
    repo = {f"i{n}": ({"number": n, "title": f"t{n}", "state": state} if state else None) for n, state in states.items()}
    return json.dumps({"data": {"repository": repo}})


def asked_numbers(command):
    import re
    return [int(n) for n in re.findall(r"i(\d+): issue", command[4])]


def test_one_query_with_an_alias_per_number_answers_for_all_of_them():
    # #1405: eleven closes made eleven sequential gh calls
    seen = []

    def runner(command):
        seen.append(command)
        return subprocess.CompletedProcess(command, 0, states_reply({1393: "CLOSED", 1394: "OPEN"}), "")

    found = ghcall.issue_states({1394, 1393}, "o/r", runner)
    assert found == {1393: {"state": "CLOSED", "title": "t1393"}, 1394: {"state": "OPEN", "title": "t1394"}}
    assert len(seen) == 1 and asked_numbers(seen[0]) == [1393, 1394] and "owner=o" in seen[0] and "name=r" in seen[0]


def test_a_number_that_is_not_an_issue_is_left_out_and_a_partial_error_answer_is_still_read():
    answer = {"data": {"repository": {"i7": {"number": 7, "title": "t7", "state": "OPEN"}, "i8": None}},
              "errors": [{"message": "Could not resolve to an Issue with the number of 8."}]}
    runner = lambda command: subprocess.CompletedProcess(command, 1, json.dumps(answer), "")        # gh exits 1 for the unresolved number
    assert ghcall.issue_states([7, 8], "o/r", runner) == {7: {"state": "OPEN", "title": "t7"}}


def test_the_numbers_are_asked_in_chunks_and_a_failure_is_none(monkeypatch):
    monkeypatch.setattr(ghcall, "ISSUE_STATE_CHUNK", 2)
    calls = []

    def runner(command):
        calls.append(asked_numbers(command))
        return subprocess.CompletedProcess(command, 0, states_reply({n: "OPEN" for n in asked_numbers(command)}), "")

    assert sorted(ghcall.issue_states(range(1, 6), "o/r", runner)) == [1, 2, 3, 4, 5]
    assert calls == [[1, 2], [3, 4], [5]]
    assert ghcall.issue_states([1], "o/r", lambda command: subprocess.CompletedProcess(command, 1, "", "boom")) is None
    assert ghcall.issue_states([1], "o/r", lambda command: subprocess.CompletedProcess(command, 0, json.dumps({"data": None}), "")) is None
    assert ghcall.issue_states([], "o/r", lambda command: pytest.fail("nothing to ask")) == {}


def test_two_weeks_come_from_one_walk_of_the_list_and_each_search_is_still_a_comparison():
    # #1410: the first pages of the closed issues were fetched once per week
    first = page_with_titles(*[(100 + i, f"n{i}", "2026-12-08") for i in range(4)] + [(90 + i, f"m{i}", "2026-11-25") for i in range(3)])
    runner = Runner([first], searched=search(4))
    counts, notes = ghcall.closed_issue_counts([("2026-12-07", "2026-12-13"), ("2026-11-23", "2026-11-29")], "o/r", runner)
    assert counts == {("2026-12-07", "2026-12-13"): 4, ("2026-11-23", "2026-11-29"): 3} and notes == []
    assert len([c for c in runner.commands if "graphql" in c]) == 1                         # one walk, not two


def test_the_walk_goes_down_to_the_earliest_start_and_a_disagreeing_range_gets_its_own_note():
    pages = [page_with_titles((5, "a", "2026-12-08")), ]
    pages[0] = json.dumps({"data": {"repository": {"issues": {"nodes": [{"number": 5, "title": "a", "closedAt": "2026-12-08T10:00:00Z",
                                                                          "updatedAt": "2026-12-08T10:00:00Z"}],
                                                              "pageInfo": {"hasNextPage": True, "endCursor": "A"}}}}})
    older = page_with_titles(*[(i, f"t{i}", "2026-11-24") for i in range(20)])
    runner = Runner([pages[0], older], searched=search(1))
    counts, notes = ghcall.closed_issue_counts([("2026-12-07", "2026-12-13"), ("2026-11-23", "2026-11-29")], "o/r", runner, compare_search=True)
    assert counts[("2026-12-07", "2026-12-13")] == 1 and counts[("2026-11-23", "2026-11-29")] == 20
    assert len(notes) == 1 and "from 2026-11-23 to 2026-11-29, the issue list 20" in notes[0]


def test_a_failed_list_falls_back_to_each_ranges_search_and_no_ranges_ask_nothing():
    counts, notes = ghcall.closed_issue_counts([("2026-12-07", "2026-12-13")], "o/r", Runner([None], searched=search(9)))
    assert counts == {("2026-12-07", "2026-12-13"): 9} and notes == []
    assert ghcall.closed_issue_counts([], "o/r", lambda command: pytest.fail("no ranges")) == ({}, [])


def stamped(*stamps):
    nodes = [{"number": i, "title": f"t{i}", "closedAt": stamp, "updatedAt": stamp} for i, stamp in enumerate(stamps, 1)]
    return json.dumps({"data": {"repository": {"issues": {"nodes": nodes, "pageInfo": {"hasNextPage": False, "endCursor": None}}}}})


LATE_SUNDAY = "2026-11-22T20:30:00Z"      # Sunday 23:30 UTC+3, but Monday 02:00 in India (UTC+5:30)


def test_the_default_zone_is_utc_and_an_issue_closed_at_midnight_edges_lands_by_the_utc_date(monkeypatch):
    # #1413: nothing said which timezone the weeks use
    monkeypatch.setattr(ghcall, "METRICS_TZ", "UTC")
    assert ghcall.local_day("2026-11-22T23:59:59Z") == "2026-11-22" and ghcall.local_day("2026-11-23T00:00:00Z") == "2026-11-23"
    runner = Runner([stamped("2026-11-22T23:59:59Z", "2026-11-23T00:00:00Z")], searched=search(2))
    assert ghcall.closed_issue_count("2026-11-16", "2026-11-22", "o/r", runner)[0] == 1
    assert ghcall.closed_issue_count("2026-11-23", "2026-11-29", "o/r", Runner([stamped("2026-11-22T23:59:59Z", "2026-11-23T00:00:00Z")], searched=search(1)))[0] == 1


@needs_zones
def test_a_local_zone_moves_the_edge_so_the_late_sunday_close_stays_in_its_week(monkeypatch):
    monkeypatch.setattr(ghcall, "METRICS_TZ", "UTC")
    assert ghcall.local_day("2026-11-22T20:30:00Z") == "2026-11-22"
    ghcall.set_metrics_timezone("Asia/Kolkata")
    try:
        assert ghcall.local_day("2026-11-22T20:30:00Z") == "2026-11-23"          # 02:00 Monday there: next week
        assert ghcall.closed_issue_count("2026-11-23", "2026-11-29", "o/r", Runner([stamped("2026-11-22T20:30:00Z")], searched=search(0)))[0] == 1
        ghcall.set_metrics_timezone("America/Los_Angeles")
        assert ghcall.local_day("2026-11-23T03:00:00Z") == "2026-11-22"           # Sunday evening there: the previous week
        assert ghcall.closed_issue_count("2026-11-16", "2026-11-22", "o/r", Runner([stamped("2026-11-23T03:00:00Z")], searched=search(0)))[0] == 1
    finally:
        ghcall.METRICS_TZ = "UTC"


@needs_zones
def test_an_unknown_zone_is_refused_and_leaves_the_setting_alone(monkeypatch):
    monkeypatch.setattr(ghcall, "METRICS_TZ", "UTC")
    with pytest.raises(ValueError, match="unknown timezone 'Mars/Olympus'"):
        ghcall.set_metrics_timezone("Mars/Olympus")
    assert ghcall.METRICS_TZ == "UTC" and ghcall.local_day("") == ""


@needs_zones
def test_the_walk_does_not_stop_early_for_a_zone_ahead_of_utc(monkeypatch):
    # an issue updated Sunday 23:00 UTC is already Monday in India: the page ending there must still be followed for a week starting Monday
    monkeypatch.setattr(ghcall, "METRICS_TZ", "UTC")
    ghcall.set_metrics_timezone("Asia/Kolkata")
    try:
        first = json.dumps({"data": {"repository": {"issues": {"nodes": [{"number": 2, "title": "b", "closedAt": "2026-11-23T08:00:00Z",
                            "updatedAt": "2026-11-22T20:00:00Z"}], "pageInfo": {"hasNextPage": True, "endCursor": "A"}}}}})
        second = stamped("2026-11-22T19:00:00Z")                                 # Monday 00:30 in India
        runner = Runner([first, second], searched=search(0))
        assert ghcall.closed_issue_count("2026-11-23", "2026-11-29", "o/r", runner)[0] == 2
        assert len([c for c in runner.commands if "graphql" in c]) == 2
    finally:
        ghcall.METRICS_TZ = "UTC"


@needs_zones
def test_the_two_commands_take_a_tz_option_and_reject_an_unknown_zone(monkeypatch, capsys):
    metrics = importlib.import_module("scripts.draft_metrics_row")
    traction = importlib.import_module("scripts.check_traction")
    monkeypatch.setattr(ghcall, "METRICS_TZ", "UTC")
    for module in (metrics, traction):
        with pytest.raises(SystemExit) as stopped:
            module.main(["--tz", "Nowhere/Land"])
        assert stopped.value.code == 2 and "unknown timezone 'Nowhere/Land'" in capsys.readouterr().err


def test_a_missing_database_is_named_in_the_error_with_the_fix(monkeypatch):
    # #1423: on Windows `--tz` failed with a plain "unknown timezone" though the name was fine
    import zoneinfo
    monkeypatch.setattr(ghcall, "METRICS_TZ", "UTC")
    monkeypatch.setattr(zoneinfo, "available_timezones", lambda: set())
    monkeypatch.setattr(zoneinfo, "ZoneInfo", lambda name: (_ for _ in ()).throw(zoneinfo.ZoneInfoNotFoundError(name)))
    with pytest.raises(ValueError, match=r"no time zone database; run `python3 -m pip install tzdata`"):
        ghcall.set_metrics_timezone("Asia/Kolkata")
    assert ghcall.METRICS_TZ == "UTC"


def test_the_test_extra_lists_tzdata_for_windows():
    from pathlib import Path
    text = (Path(__file__).resolve().parents[1] / "pyproject.toml").read_text(encoding="utf-8")
    assert "tzdata>=2023.3; sys_platform == 'win32'" in text.split("\ntest = ", 1)[1].split("\n", 1)[0]


def test_utc_needs_no_database_so_the_default_works_on_a_machine_without_one(monkeypatch):
    import zoneinfo
    monkeypatch.setattr(ghcall, "METRICS_TZ", "UTC")
    monkeypatch.setattr(zoneinfo, "ZoneInfo", lambda name: (_ for _ in ()).throw(zoneinfo.ZoneInfoNotFoundError(name)))
    assert ghcall.local_day("2026-11-22T23:59:59Z") == "2026-11-22" and ghcall.local_day("2026-11-23T00:00:00Z") == "2026-11-23"
    ghcall.set_metrics_timezone("utc")                                         # also accepted without a lookup
    assert ghcall.METRICS_TZ == "UTC"


def test_a_walk_cut_short_by_the_page_limit_is_none_with_a_note_not_a_partial_count(monkeypatch, capsys):
    # #1424: a very old start could run out of pages and silently count too few issues
    monkeypatch.setattr(ghcall, "MAX_ISSUE_PAGES", 2)
    endless = Runner([page("2026-11-17", has_next=True, cursor=str(i), updated="2026-11-17") for i in range(5)])
    assert ghcall.closed_issues("2026-01-01", None, "o/r", endless) is None
    assert len([c for c in endless.commands if "graphql" in c]) == 2
    assert "could not be walked back to 2026-01-01 within 2 pages" in capsys.readouterr().err
    # the count then has no list answer and falls back to the search, which is said to be the only source left
    again = Runner([page("2026-11-17", has_next=True, cursor=str(i), updated="2026-11-17") for i in range(5)], searched=search(7))
    assert ghcall.closed_issue_count("2026-01-01", None, "o/r", again) == (7, None)


def test_a_walk_that_ends_exactly_at_the_limit_with_no_next_page_still_counts(monkeypatch, capsys):
    monkeypatch.setattr(ghcall, "MAX_ISSUE_PAGES", 2)
    first = page("2026-11-20", has_next=True, cursor="A", updated="2026-11-20")
    last = page("2026-11-18", has_next=False)
    assert len(ghcall.closed_issues("2026-11-16", None, "o/r", Runner([first, last]))) == 2
    assert capsys.readouterr().err == ""
    reached = page("2026-11-20", has_next=True, cursor="A", updated="2026-11-01")              # a page that ends before the start also stops
    assert len(ghcall.closed_issues("2026-11-16", None, "o/r", Runner([reached]))) == 1


def test_the_search_is_not_asked_by_default_and_prints_no_note_when_the_list_answers(monkeypatch):
    # #1422: two more requests per run to an index that was shown to be wrong
    monkeypatch.setattr(ghcall, "COMPARE_SEARCH", False)
    days = ["2026-11-17"] * 33
    runner = Runner([page(*days)], searched=search(2))
    assert ghcall.closed_issue_count("2026-11-16", "2026-11-22", "o/r", runner) == (33, None)
    assert [c for c in runner.commands if "search/issues" in c] == []


def test_the_search_is_the_fallback_when_the_list_fails_and_the_comparison_with_the_flag_or_the_global(monkeypatch):
    monkeypatch.setattr(ghcall, "COMPARE_SEARCH", False)
    fallback = Runner([None], searched=search(9))
    assert ghcall.closed_issue_count("2026-11-16", "2026-11-22", "o/r", fallback) == (9, None)
    assert len([c for c in fallback.commands if "search/issues" in c]) == 1
    days = ["2026-11-17"] * 33
    runner = Runner([page(*days)], searched=search(2))
    assert ghcall.closed_issue_count("2026-11-16", "2026-11-22", "o/r", runner, compare_search=True)[1].startswith("note: the search API counts 2")
    ghcall.set_compare_search(True)
    try:
        assert ghcall.closed_issue_count("2026-11-16", "2026-11-22", "o/r", Runner([page(*days)], searched=search(2)))[1] is not None
        assert ghcall.closed_issue_count("2026-11-16", "2026-11-22", "o/r", Runner([page(*days)], searched=search(2)), compare_search=False)[1] is None
    finally:
        ghcall.set_compare_search(False)


def test_the_two_commands_take_compare_search_and_switch_it_off_again_on_the_next_run(monkeypatch):
    metrics = importlib.import_module("scripts.draft_metrics_row")
    traction = importlib.import_module("scripts.check_traction")
    monkeypatch.setattr(ghcall, "COMPARE_SEARCH", False)
    for module in (metrics, traction):
        module.main(["--compare-search", "--row", "2026-W01", "--update"] if module is metrics else ["--compare-search"])
        assert ghcall.COMPARE_SEARCH is True
        module.main(["--row", "2026-W01", "--update"] if module is metrics else [])
        assert ghcall.COMPARE_SEARCH is False
