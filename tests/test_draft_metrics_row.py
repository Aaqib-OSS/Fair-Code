"""scripts/draft_metrics_row.py prints the next METRICS.md weekly row from GitHub's figures (#1242)."""
import datetime
import importlib
import json

import pytest

script = importlib.import_module("scripts.draft_metrics_row")
traction = importlib.import_module("scripts.check_traction")

METRICS = """| Week | Stars | Forks | Watching | Contributors | Social Views | Countries | Issues Closed | Code Audits |
|------|------:|------:|---------:|-------------:|-------------:|----------:|--------------:|------------:|
| 2026-W42 | 51 | 58 | 8 | 53 | 30K+ total | 20 | 123 | 7 total |
| 2026-W43 | 53 | 64 | 8 | 55 | 30K+ total | 20 | 76 | 7 total |

> a note
"""
LIVE = {"stars": 54, "forks": 67, "watching": 8, "contributors": 58, "issues_closed": 12}


def test_iso_week_and_week_start_handle_the_year_boundary():
    assert script.iso_week(datetime.date(2026, 11, 1)) == "2026-W44"
    assert script.iso_week(datetime.date(2026, 12, 31)) == "2026-W53"
    assert script.iso_week(datetime.date(2027, 1, 1)) == "2026-W53"
    assert script.week_start(datetime.date(2026, 11, 1)) == datetime.date(2026, 10, 26)   # a Sunday belongs to the week before


def test_the_next_row_uses_github_figures_and_carries_the_hand_written_cells():
    previous = script.latest_row(METRICS)
    assert previous[0] == "2026-W43"
    row = script.build_row(previous, LIVE, datetime.date(2026, 11, 3))
    assert row == "| 2026-W45 | 54 | 67 | 8 | 58 | 30K+ total | 20 | 12 | 7 total |"


def test_a_row_for_the_same_week_is_refused():
    with pytest.raises(ValueError, match="already for 2026-W43"):
        script.build_row(script.latest_row(METRICS), LIVE, datetime.date(2026, 10, 22))


def test_the_printed_row_passes_the_live_traction_comparison(tmp_path, capsys):
    metrics = tmp_path / "METRICS.md"
    metrics.write_text(METRICS, encoding="utf-8")
    data = tmp_path / "live.json"
    data.write_text(json.dumps(LIVE), encoding="utf-8")

    assert script.main(["--file", str(metrics), "--date", "2026-11-03", "--live-data", str(data)]) == 0
    row = capsys.readouterr().out.strip()

    observations = traction.metrics_observations(METRICS.replace("> a note", row) + "\n![Stars](https://img.shields.io/badge/Stars-54-x)")[0]
    assert traction.live_differences([o for o in observations if "weekly row" in o[1]], LIVE) == []


def test_main_exits_1_for_a_repeated_week_and_2_without_gh(tmp_path, capsys, monkeypatch):
    metrics = tmp_path / "METRICS.md"
    metrics.write_text(METRICS, encoding="utf-8")
    data = tmp_path / "live.json"
    data.write_text(json.dumps(LIVE), encoding="utf-8")
    assert script.main(["--file", str(metrics), "--date", "2026-10-22", "--live-data", str(data)]) == 1
    assert "already for 2026-W43" in capsys.readouterr().err

    monkeypatch.setattr(script.shutil, "which", lambda name: None)
    assert script.main(["--file", str(metrics), "--date", "2026-11-03"]) == 2
    assert "needs the GitHub CLI" in capsys.readouterr().err


def test_the_real_metrics_file_has_a_newest_row_to_carry_over():
    cells = script.latest_row((script.ROOT / "METRICS.md").read_text(encoding="utf-8"))
    assert len(cells) == 9 and cells[0].startswith("2026-W")


def test_pending_closes_are_added_to_the_issues_closed_cell(tmp_path, capsys):
    # #1251: 12 already closed this week + 16 the sweep's commits close on merge
    metrics = tmp_path / "METRICS.md"
    metrics.write_text(METRICS, encoding="utf-8")
    data = tmp_path / "live.json"
    data.write_text(json.dumps({**LIVE, "pending_closes": 16}), encoding="utf-8")
    assert script.main(["--file", str(metrics), "--date", "2026-11-03", "--live-data", str(data)]) == 0
    assert capsys.readouterr().out.strip() == "| 2026-W45 | 54 | 67 | 8 | 58 | 30K+ total | 20 | 28 | 7 total |"


def test_open_issues_are_counted_and_a_closed_one_is_not(monkeypatch):
    states = {1: {"state": "OPEN", "title": "First issue"}, 2: {"state": "CLOSED", "title": "Second issue"}, 3: {"state": "OPEN", "title": "Third issue"}}
    asked = []
    monkeypatch.setattr(script, "issue_states", lambda numbers, repo: asked.append((sorted(numbers), repo)) or states)
    assert script.fetch_open_issues({1, 2, 3}, "o/r") == [{"number": 1, "title": "First issue"}, {"number": 3, "title": "Third issue"}]
    assert script.fetch_open_among({1, 2, 3}, "o/r") == 2
    assert asked == [([1, 2, 3], "o/r")] * 2                                    # one query for all the numbers each time (#1405)
    monkeypatch.setattr(script, "issue_states", lambda numbers, repo: None)
    assert script.fetch_open_among({1}, "o/r") is None and script.fetch_open_issues({1}, "o/r") is None


def test_pending_closes_online_uses_the_local_commit_closes(monkeypatch, tmp_path, capsys):
    metrics = tmp_path / "METRICS.md"
    metrics.write_text(METRICS, encoding="utf-8")
    refs = importlib.import_module("scripts.check_issue_refs")
    monkeypatch.setattr(script.shutil, "which", lambda name: "/usr/bin/gh")
    monkeypatch.setattr(traction, "fetch_live", lambda repo=traction.REPO: {"stars": 54, "forks": 67, "watching": 8, "contributors": 58})
    monkeypatch.setattr(script, "fetch_issues_closed", lambda since, repo: 10)
    monkeypatch.setattr(refs, "local_commits_close", lambda *a, **k: {5, 6, 7})
    monkeypatch.setattr(script, "fetch_open_among", lambda numbers, repo: len(numbers))
    assert script.main(["--file", str(metrics), "--date", "2026-11-03", "--pending-closes"]) == 0
    assert "| 13 |" in capsys.readouterr().out


README_FIXTURE = """| Metric | Count |
|--------|------:|
| GitHub Stars | 53 |
| External Contributors | 54 |
| Forks | 64 |
| Watching | 8 |
| Combined Social Reach (Instagram + LinkedIn) | 30K+ |
"""
ROADMAP_FIXTURE = """| Stars | Contributors | Forks | Watching | Social Reach | Countries | Audits | Explainers | CI |
|:-:|:-:|:-:|:-:|:-:|:-:|:-:|:-:|:-:|
| 53 | 55 | 64 | 8 | 30K+ | 20 | 7 | 114 | ok |
"""
METRICS_FIXTURE = """![Stars](https://img.shields.io/badge/Stars-53-brightgreen?style=flat-square)
![Contributors](https://img.shields.io/badge/Contributors-55-blue?style=flat-square)
![Forks](https://img.shields.io/badge/Forks-64-orange?style=flat-square)
![Watching](https://img.shields.io/badge/Watching-8-yellow?style=flat-square)
![Countries](https://img.shields.io/badge/Countries-20-informational?style=flat-square)

""" + METRICS + """
## Targets

| Metric | Current | Target | Timeline |
|--------|--------:|-------:|----------|
| Stars | 53 | 50+ | End of 2026 |
| Forks | 64 | 75+ | End of 2026 |
| Watching | 8 | 12+ | End of 2026 |
| Contributors | 55 | 20+ | End of 2026 |
| Social reach | 30K+ | 40K+ | End of 2026 |
| Issues closed | 55 (this week, since 2026-10-19) | Track weekly | Ongoing |
"""


def _site(tmp_path):
    (tmp_path / "README.md").write_text(README_FIXTURE, encoding="utf-8")
    (tmp_path / "ROADMAP.md").write_text(ROADMAP_FIXTURE, encoding="utf-8")
    (tmp_path / "METRICS.md").write_text(METRICS_FIXTURE, encoding="utf-8")
    return tmp_path


def test_apply_updates_every_place_and_leaves_check_traction_live_passing(tmp_path, capsys):
    # #1252
    site = _site(tmp_path)
    data = tmp_path / "live.json"
    data.write_text(json.dumps(LIVE), encoding="utf-8")
    assert script.main(["--file", str(site / "METRICS.md"), "--date", "2026-11-03", "--live-data", str(data), "--apply"]) == 0
    assert "updated: README.md, ROADMAP.md, METRICS.md" in capsys.readouterr().err

    assert "| GitHub Stars | 54 |" in (site / "README.md").read_text(encoding="utf-8")
    assert "| External Contributors | 57 |" in (site / "README.md").read_text(encoding="utf-8")
    assert "| 54 | 58 | 67 | 8 | 30K+ | 20 | 7 | 114 | ok |" in (site / "ROADMAP.md").read_text(encoding="utf-8")
    metrics = (site / "METRICS.md").read_text(encoding="utf-8")
    assert "badge/Stars-54-" in metrics and "badge/Contributors-58-" in metrics and "badge/Countries-20-" in metrics
    assert "| Forks | 67 | 75+ |" in metrics and "| Social reach | 30K+ |" in metrics
    assert metrics.index("| 2026-W45 |") > metrics.index("| 2026-W43 |")

    observations = traction.collect(site)[0]
    assert traction.live_differences(observations, LIVE) == []


def test_apply_changes_nothing_when_a_cell_cannot_be_found(tmp_path):
    site = _site(tmp_path)
    (site / "README.md").write_text(README_FIXTURE.replace("| Forks | 64 |\n", ""), encoding="utf-8")
    before = {name: (site / name).read_text(encoding="utf-8") for name in ("README.md", "ROADMAP.md", "METRICS.md")}
    with pytest.raises(ValueError, match="README Forks row"):
        script.apply_figures(site, LIVE, "| 2026-W45 | 54 | 67 | 8 | 58 | 30K+ total | 20 | 12 | 7 total |")
    assert {name: (site / name).read_text(encoding="utf-8") for name in before} == before


def test_draft_note_lists_the_closed_issues_figure_moves_and_people():
    # #1262
    note = script.draft_note(
        "2026-W45", datetime.date(2026, 11, 2), script.latest_row(METRICS), LIVE,
        [{"number": 12, "title": "Second thing"}, {"number": 7, "title": "First thing"}],
        ["bob: 2 merged PR(s) after the snapshot (#101, #102); count to update", "    #101 fix: a thing",
         "newbie: 1 merged PR(s) after the snapshot (#103); no entry yet"])
    assert note.startswith("> **2026-W45 - DRAFT, 2 issue(s) closed since 2026-11-02:** First thing (#7); Second thing (#12).")
    assert "stars `53 → 54`, forks `64 → 67`, watching unchanged at 8, contributors `55 → 58`" in note
    assert note.endswith("Merged after the CONTRIBUTORS.md snapshot: @bob, @newbie.")


def test_draft_note_with_nothing_closed_or_pending_says_so():
    note = script.draft_note("2026-W45", datetime.date(2026, 11, 2), script.latest_row(METRICS),
                             {"stars": 53, "forks": 64, "watching": 8, "contributors": 55}, [], [])
    assert "0 issue(s) closed" in note and "none yet" in note and "Merged after" not in note


def test_main_note_prints_the_row_then_the_draft_from_saved_data(tmp_path, capsys):
    metrics = tmp_path / "METRICS.md"
    metrics.write_text(METRICS, encoding="utf-8")

    data = tmp_path / "live.json"
    data.write_text(
        json.dumps({
            **LIVE,
            "closed_issues": [
                {"number": 7, "title": "First thing"}
            ],
            "pending": [
                "bob: 1 merged PR(s) after the snapshot (#9); count to update"
            ],
            "pending_issues": [
                {"number": 10, "title": "Fix metrics note"},
                {"number": 11, "title": "Update issue tracking"}
            ]
        }),
        encoding="utf-8"
    )

    assert script.main([
        "--file", str(metrics),
        "--date", "2026-11-03",
        "--live-data", str(data),
        "--note"
    ]) == 0

    out = capsys.readouterr().out.splitlines()

    assert out[0].startswith("| 2026-W45 |")
    assert out[1] == ""

    assert "First thing (#7)" in out[2]
    assert "Fix metrics note (#10, closing on merge)" in out[2]
    assert "Update issue tracking (#11, closing on merge)" in out[2]
    assert "@bob" in out[2]


def test_apply_rewrites_the_targets_issues_closed_row_from_the_new_weekly_row(tmp_path):
    # #1273: the row said 55 (since 2026-10-19) while the newest weekly row said something else
    site = _site(tmp_path)
    script.main(["--file", str(site / "METRICS.md"), "--date", "2026-11-04", "--live-data", _live_file(tmp_path), "--apply"])
    metrics = (site / "METRICS.md").read_text(encoding="utf-8")
    assert "| Issues closed | 12 (this week, since 2026-11-02) | Track weekly | Ongoing |" in metrics
    assert "| 2026-W45 | 54 | 67 | 8 | 58 | 30K+ total | 20 | 12 | 7 total |" in metrics


def test_apply_includes_pending_closes_in_the_targets_row(tmp_path):
    site = _site(tmp_path)
    data = tmp_path / "live2.json"
    data.write_text(json.dumps({**LIVE, "pending_closes": 4}), encoding="utf-8")
    script.main(["--file", str(site / "METRICS.md"), "--date", "2026-11-04", "--live-data", str(data), "--apply"])
    assert "| Issues closed | 16 (this week, since 2026-11-02) |" in (site / "METRICS.md").read_text(encoding="utf-8")


def _live_file(tmp_path):
    path = tmp_path / "live.json"
    path.write_text(json.dumps(LIVE), encoding="utf-8")
    return str(path)


def test_a_row_for_the_current_week_is_refused_unless_update_is_given_and_vice_versa():
    # #1286
    previous = script.latest_row(METRICS)
    with pytest.raises(ValueError, match=r"already for 2026-W43 \(use --update"):
        script.build_row(previous, LIVE, datetime.date(2026, 10, 22))
    with pytest.raises(ValueError, match="not 2026-W45: drop --update"):
        script.build_row(previous, LIVE, datetime.date(2026, 11, 3), update=True)
    row = script.build_row(previous, LIVE, datetime.date(2026, 10, 22), update=True)
    assert row == "| 2026-W43 | 54 | 67 | 8 | 58 | 30K+ total | 20 | 12 | 7 total |"      # hand-written cells kept


def test_apply_with_update_rewrites_the_newest_row_in_place(tmp_path, capsys):
    site = _site(tmp_path)
    assert script.main(["--file", str(site / "METRICS.md"), "--date", "2026-10-22", "--live-data", _live_file(tmp_path),
                        "--update", "--apply"]) == 0
    metrics = (site / "METRICS.md").read_text(encoding="utf-8")
    assert metrics.count("| 2026-W43 |") == 1 and "| 2026-W43 | 54 | 67 | 8 | 58 | 30K+ total | 20 | 12 | 7 total |" in metrics
    assert "| 2026-W42 | 51 | 58 | 8 | 53 |" in metrics                         # the earlier week is untouched
    assert "| Issues closed | 12 (this week, since 2026-10-19) |" in metrics
    assert "badge/Stars-54-" in metrics


def test_update_note_compares_with_the_week_before_the_refreshed_one(tmp_path, capsys):
    metrics = tmp_path / "METRICS.md"
    metrics.write_text(METRICS, encoding="utf-8")
    data = tmp_path / "live.json"
    data.write_text(json.dumps({**LIVE, "closed_issues": [], "pending": []}), encoding="utf-8")
    assert script.main(["--file", str(metrics), "--date", "2026-10-22", "--live-data", str(data), "--update", "--note"]) == 0
    assert "stars `51 → 54`" in capsys.readouterr().out                          # W42 had 51 stars; W43 is being refreshed


def test_latest_row_can_look_back_and_complains_when_there_is_nothing_there():
    assert script.latest_row(METRICS, back=1)[0] == "2026-W42"
    with pytest.raises(ValueError, match="no weekly row 2 before"):
        script.latest_row(METRICS, back=2)


EARLIER = {"stars": 54, "forks": 82, "watching": 8, "contributors": 65, "issues_closed": 33}


def test_an_earlier_row_is_rebuilt_from_the_figures_with_its_hand_written_cells_kept():
    # #1359: the W47 row stayed at 79 forks and 22 issues closed after the W48 row was added, and --update refused it
    text, row = script.refresh_earlier_row(METRICS, "2026-W42", EARLIER)
    assert row == "| 2026-W42 | 54 | 82 | 8 | 65 | 30K+ total | 20 | 33 | 7 total |"
    assert text == METRICS.replace("| 2026-W42 | 51 | 58 | 8 | 53 | 30K+ total | 20 | 123 | 7 total |", row)      # nothing else moved


def test_the_newest_week_an_unknown_week_and_a_malformed_week_are_refused():
    with pytest.raises(ValueError, match="newest row: use --update without --row"):
        script.refresh_earlier_row(METRICS, "2026-W43", EARLIER)
    with pytest.raises(ValueError, match=r"no row for 2026-W30; the weeks are 2026-W42, 2026-W43"):
        script.refresh_earlier_row(METRICS, "2026-W30", EARLIER)
    for bad in ("W42", "2026-W99", "2026-42"):
        with pytest.raises(ValueError):
            script.refresh_earlier_row(METRICS, bad, EARLIER)


def test_week_range_is_monday_to_sunday():
    assert script.week_range("2026-W47") == (datetime.date(2026, 11, 16), datetime.date(2026, 11, 22))
    assert script.week_range("2026-W53")[0] == datetime.date(2026, 12, 28)


def test_the_issues_closed_count_for_an_earlier_week_is_bounded_on_both_sides(monkeypatch):
    seen = []
    monkeypatch.setattr(script, "closed_issue_count", lambda start, end, repo: seen.append((start, end)) or (33, None))
    assert script.fetch_issues_closed(datetime.date(2026, 11, 16), "o/r", datetime.date(2026, 11, 22)) == 33
    script.fetch_issues_closed(datetime.date(2026, 11, 16), "o/r")
    assert seen == [("2026-11-16", "2026-11-22"), ("2026-11-16", None)]


def test_row_with_apply_rewrites_only_that_row_and_without_it_prints(tmp_path, capsys):
    site = _site(tmp_path)
    before = (site / "METRICS.md").read_text(encoding="utf-8")
    live = tmp_path / "earlier.json"
    live.write_text(json.dumps(EARLIER), encoding="utf-8")
    base = ["--file", str(site / "METRICS.md"), "--live-data", str(live), "--row", "2026-W42", "--update", "--date", "2026-10-22"]
    assert script.main(base) == 0 and capsys.readouterr().out.strip() == "| 2026-W42 | 54 | 82 | 8 | 65 | 30K+ total | 20 | 33 | 7 total |"
    assert (site / "METRICS.md").read_text(encoding="utf-8") == before            # printing changes nothing
    assert script.main([*base, "--apply"]) == 0
    after = (site / "METRICS.md").read_text(encoding="utf-8")
    assert len(after.splitlines()) == len(before.splitlines())
    assert [l for l in after.splitlines() if "2026-W42" in l] == ["| 2026-W42 | 54 | 82 | 8 | 65 | 30K+ total | 20 | 33 | 7 total |"]
    assert {l for l in before.splitlines()} - {l for l in after.splitlines()} <= {l for l in before.splitlines() if "2026-W42" in l}
    assert (site / "README.md").read_text(encoding="utf-8") == README_FIXTURE            # the figures and badges follow the newest row only
    assert (site / "ROADMAP.md").read_text(encoding="utf-8") == ROADMAP_FIXTURE


def test_row_needs_update_and_reports_its_own_errors(tmp_path, capsys):
    site = _site(tmp_path)
    live = tmp_path / "earlier.json"
    live.write_text(json.dumps(EARLIER), encoding="utf-8")
    common = ["--file", str(site / "METRICS.md"), "--live-data", str(live), "--date", "2026-10-22"]
    assert script.main([*common, "--row", "2026-W42"]) == 1 and "--row goes with --update" in capsys.readouterr().err
    assert script.main([*common, "--row", "2026-W44", "--update"]) == 1 and "no row for 2026-W44" in capsys.readouterr().err
    assert script.main([*common, "--row", "2026-W99", "--update"]) == 1 and "not a week" in capsys.readouterr().err


def _row_args(tmp_path, week, *extra):
    site = _site(tmp_path)
    live = tmp_path / "earlier.json"
    live.write_text(json.dumps(EARLIER), encoding="utf-8")
    return ["--file", str(site / "METRICS.md"), "--live-data", str(live), "--row", week, "--update", *extra]


def test_the_output_says_the_figures_are_todays_and_keeps_the_row_alone_on_stdout(tmp_path, capsys):
    # #1368: a refreshed W44 row could be taken for the W44 figures
    assert script.main(_row_args(tmp_path, "2026-W42", "--date", "2026-10-22")) == 0
    captured = capsys.readouterr()
    assert captured.out.strip() == "| 2026-W42 | 54 | 82 | 8 | 65 | 30K+ total | 20 | 33 | 7 total |"
    assert "today's figures, not 2026-W42's" in captured.err and "only the issues closed were counted over that week" in captured.err


def test_a_week_more_than_four_weeks_back_is_refused_unless_the_figures_are_forced(tmp_path, capsys):
    # W42 is five weeks before W47
    args = _row_args(tmp_path, "2026-W42", "--date", "2026-11-19")
    assert script.main(args) == 1
    err = capsys.readouterr().err
    assert "2026-W42 is 5 weeks back" in err and "--force-current-figures" in err
    assert script.main([*args, "--force-current-figures"]) == 0 and "today's figures" in capsys.readouterr().err
    assert script.main(_row_args(tmp_path, "2026-W42", "--date", "2026-11-12")) == 0        # exactly four weeks back is allowed


def test_the_help_and_the_docs_carry_the_caveat(capsys):
    with pytest.raises(SystemExit):
        script.main(["--help"])
    text = " ".join(capsys.readouterr().out.split())
    assert "today's figures, not that week's" in text and "--force-current-figures" in text
    from pathlib import Path
    assert "today's figures" in (Path(__file__).resolve().parents[1] / "CONTRIBUTING.md").read_text(encoding="utf-8")


def test_only_the_issues_closed_cell_changes_and_no_live_figures_are_needed():
    # #1385: --row WEEK --update also wrote today's stars and forks into a week whose only wrong cell was the issue count
    text, row = script.refresh_issues_closed_only(METRICS, "2026-W42", 130)
    assert row == "| 2026-W42 | 51 | 58 | 8 | 53 | 30K+ total | 20 | 130 | 7 total |"
    assert text == METRICS.replace("| 123 |", "| 130 |")
    with pytest.raises(ValueError, match="newest row: use --update without --row"):
        script.refresh_issues_closed_only(METRICS, "2026-W43", 1)
    with pytest.raises(ValueError, match="no row for 2026-W30"):
        script.refresh_issues_closed_only(METRICS, "2026-W30", 1)
    with pytest.raises(ValueError):
        script.refresh_issues_closed_only(METRICS, "W42", 1)


def test_the_command_prints_the_row_and_with_apply_rewrites_only_that_cell_whatever_the_age(tmp_path, capsys):
    site = _site(tmp_path)
    before = (site / "METRICS.md").read_text(encoding="utf-8")
    live = tmp_path / "count.json"
    live.write_text(json.dumps({"issues_closed": 40}), encoding="utf-8")                 # no stars, forks or contributors in it
    base = ["--file", str(site / "METRICS.md"), "--live-data", str(live), "--row", "2026-W42", "--only-issues-closed", "--date", "2026-12-13"]
    assert script.main(base) == 0
    captured = capsys.readouterr()
    assert captured.out.strip() == "| 2026-W42 | 51 | 58 | 8 | 53 | 30K+ total | 20 | 40 | 7 total |"        # W42 is ten weeks back: allowed
    assert "only the Issues Closed cell of 2026-W42 was changed" in captured.err and (site / "METRICS.md").read_text(encoding="utf-8") == before
    assert script.main([*base, "--apply"]) == 0
    after = (site / "METRICS.md").read_text(encoding="utf-8")
    assert {l for l in before.splitlines()} - {l for l in after.splitlines()} == {l for l in before.splitlines() if "2026-W42" in l}
    assert (site / "README.md").read_text(encoding="utf-8") == README_FIXTURE and (site / "ROADMAP.md").read_text(encoding="utf-8") == ROADMAP_FIXTURE


def test_the_flag_needs_a_count_and_cannot_be_combined_with_update(tmp_path, capsys):
    site = _site(tmp_path)
    live = tmp_path / "nocount.json"
    live.write_text(json.dumps({"stars": 5}), encoding="utf-8")
    common = ["--file", str(site / "METRICS.md"), "--row", "2026-W42"]
    assert script.main([*common, "--only-issues-closed", "--live-data", str(live)]) == 2
    assert "integer issues_closed" in capsys.readouterr().err
    assert script.main([*common, "--only-issues-closed", "--update", "--live-data", str(live)]) == 1
    assert "alternatives" in capsys.readouterr().err
    assert script.main([*common, "--live-data", str(live)]) == 1 and "--update or --only-issues-closed" in capsys.readouterr().err


def test_skipped_weeks_lists_the_weeks_between_two_rows_including_across_a_year():
    # #1401: the rows went from 2026-W48 to 2026-W50 and nothing said W49 was missing
    assert script.skipped_weeks("2026-W48", "2026-W50") == ["2026-W49"]
    assert script.skipped_weeks("2026-W48", "2026-W49") == [] and script.skipped_weeks("2026-W48", "2026-W48") == []
    assert script.skipped_weeks("2026-W50", "2026-W48") == []
    assert script.skipped_weeks("2026-W52", "2027-W02") == ["2026-W53", "2027-W01"]               # 2026 has 53 ISO weeks
    assert script.skipped_weeks("2026-W42", "2026-W46") == ["2026-W43", "2026-W44", "2026-W45"]


def test_gap_rows_carry_the_newest_rows_cells_and_use_the_count_for_each_week():
    previous = script.latest_row(METRICS)
    rows = script.gap_rows(previous, ["2026-W44", "2026-W45"], {"2026-W44": 7, "2026-W45": 9}.get)
    assert rows == ["| 2026-W44 | 53* | 64* | 8* | 55* | 30K+ total | 20 | 7 | 7 total |", "| 2026-W45 | 53* | 64* | 8* | 55* | 30K+ total | 20 | 9 | 7 total |"]


def _gap_args(tmp_path, *extra, issues=None):
    site = _site(tmp_path)
    live = tmp_path / "live.json"
    live.write_text(json.dumps({**LIVE, "gap_issues_closed": issues or {}}), encoding="utf-8")
    return site, ["--file", str(site / "METRICS.md"), "--live-data", str(live), "--date", "2026-11-12", *extra]      # W46, two weeks after W43


def test_a_gap_is_noted_on_stderr_and_filled_only_with_the_flag(tmp_path, capsys):
    site, args = _gap_args(tmp_path)
    assert script.main(args) == 0
    captured = capsys.readouterr()
    assert captured.out.strip() == "| 2026-W46 | 54 | 67 | 8 | 58 | 30K+ total | 20 | 12 | 7 total |"           # the new row alone
    assert "note: no row for 2026-W44, 2026-W45 (the newest row is 2026-W43); --fill-gap adds them" in captured.err
    (tmp_path / "b").mkdir()
    site, args = _gap_args(tmp_path / "b", "--fill-gap", issues={"2026-W44": 4, "2026-W45": 6})
    assert script.main(args) == 0
    out = capsys.readouterr().out.strip().splitlines()
    assert out == ["| 2026-W44 | 53* | 64* | 8* | 55* | 30K+ total | 20 | 4 | 7 total |", "| 2026-W45 | 53* | 64* | 8* | 55* | 30K+ total | 20 | 6 | 7 total |",
                   "| 2026-W46 | 54 | 67 | 8 | 58 | 30K+ total | 20 | 12 | 7 total |"]


def test_apply_with_fill_gap_inserts_the_skipped_rows_before_the_new_one_in_order(tmp_path, capsys):
    (tmp_path / "w").mkdir()
    site, args = _gap_args(tmp_path / "w", "--fill-gap", "--apply", issues={"2026-W44": 4, "2026-W45": 6})
    assert script.main(args) == 0
    rows = [line.split("|")[1].strip() for line in (site / "METRICS.md").read_text(encoding="utf-8").splitlines() if line.startswith("| 2026-W")]
    assert rows[-4:] == ["2026-W43", "2026-W44", "2026-W45", "2026-W46"]
    assert rows.count("2026-W44") == 1 and rows.index("2026-W44") < rows.index("2026-W45") < rows.index("2026-W46")


def test_no_note_without_a_gap_and_none_with_update_and_a_missing_count_is_an_error(tmp_path, capsys, monkeypatch):
    site = _site(tmp_path)
    live = tmp_path / "live.json"
    live.write_text(json.dumps(LIVE), encoding="utf-8")
    assert script.main(["--file", str(site / "METRICS.md"), "--live-data", str(live), "--date", "2026-11-03"]) == 0         # W45 after W43: W44 is skipped, so a note is printed
    capsys.readouterr()
    assert script.main(["--file", str(site / "METRICS.md"), "--live-data", str(live), "--date", "2026-10-22", "--update"]) == 0
    assert "no row for" not in capsys.readouterr().err
    monkeypatch.setattr(script, "fetch_issues_closed", lambda since, repo, until=None: None)
    assert script.main(["--file", str(site / "METRICS.md"), "--live-data", str(live), "--date", "2026-11-12", "--fill-gap"]) == 1
    assert "could not count the issues closed in 2026-W44" in capsys.readouterr().err


def test_carried_figures_are_marked_and_a_marked_figure_is_not_marked_twice():
    # #1414: a row added by --fill-gap looked like a measurement
    previous = ["2026-W44", "53*", "64*", "8*", "55*", "30K+ total", "20", "7", "7 total"]
    assert script.gap_rows(previous, ["2026-W45"], lambda week: 3) == ["| 2026-W45 | 53* | 64* | 8* | 55* | 30K+ total | 20 | 3 | 7 total |"]
    plain = script.gap_rows(script.latest_row(METRICS), ["2026-W44"], lambda week: 5)[0]
    assert "| 2026-W44 | 53* | 64* | 8* | 55* |" in plain and "| 5 | 7 total |" in plain          # the counted issues closed is not marked


def test_the_note_and_the_next_row_read_a_marked_row_as_numbers():
    previous = ["2026-W44", "53*", "64*", "8*", "55*", "30K+ total", "20", "7", "7 total"]
    note = script.draft_note("2026-W46", datetime.date(2026, 11, 9), previous, LIVE, [], [])
    assert "stars `53 → 54`" in note and "forks `64 → 67`" in note and "*" not in note.split("Figures:")[1]
    row = script.build_row(previous, LIVE, datetime.date(2026, 11, 12))
    assert row == "| 2026-W46 | 54 | 67 | 8 | 58 | 30K+ total | 20 | 12 | 7 total |"                # a real row after a filled one has no mark


def test_apply_adds_the_legend_once_when_it_writes_marked_rows(tmp_path, capsys):
    site = _site(tmp_path)
    (site / "METRICS.md").write_text((site / "METRICS.md").read_text(encoding="utf-8") + "\n- Issues closed = issues resolved that week\n", encoding="utf-8")
    live = tmp_path / "live.json"
    live.write_text(json.dumps({**LIVE, "gap_issues_closed": {"2026-W44": 4, "2026-W45": 6}}), encoding="utf-8")
    args = ["--file", str(site / "METRICS.md"), "--live-data", str(live), "--date", "2026-11-12", "--fill-gap", "--apply"]
    assert script.main(args) == 0
    text = (site / "METRICS.md").read_text(encoding="utf-8")
    assert text.count(script.LEGEND) == 1 and "- Issues closed = issues resolved that week\n" + script.LEGEND in text
    assert script.ensure_legend(text) == text and script.ensure_legend("no bullet here") == "no bullet here"
