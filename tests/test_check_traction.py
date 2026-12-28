"""scripts/check_traction.py keeps the traction figures in step across README, ROADMAP and METRICS (#1097)."""
import subprocess
import importlib
from pathlib import Path

import pytest

check = importlib.import_module("scripts.check_traction")
REAL_PREFETCH = check.prefetch_issue_counts


@pytest.fixture(autouse=True)
def no_real_issue_walk(monkeypatch):
    """main() prefetches two weeks of closed issues from GitHub (#1410); a test that does not care must not ask the real API."""
    monkeypatch.setattr(check, "prefetch_issue_counts", lambda weeks, repo=check.REPO: None)
    check.PREFETCHED.clear()

README = """| Metric | Count |
|--------|------:|
| GitHub Stars | 51 |
| External Contributors | 53 |
| Forks | 63 |
| Watching | 8 |
| Combined Social Reach (Instagram + LinkedIn) | 30K+ |
| Countries Reached (Website Visitors) | 20 |
| Code Audits Published | 7 |

<details>
<summary><strong>Show 2 completed items</strong></summary>

- [x] One
- [x] Two
- [ ] Not done

</details>
"""
ROADMAP = """| Stars | Contributors | Forks | Watching | Social Reach | Countries | Audits | Explainers | CI |
|:-:|:-:|:-:|:-:|:-:|:-:|:-:|:-:|:-:|
| 51 | 54 | 63 | 8 | 30K+ | 20 | 7 | 82 | ok |
"""
METRICS = """![Stars](https://img.shields.io/badge/Stars-51-brightgreen?style=flat-square)
![Contributors](https://img.shields.io/badge/Contributors-54-blue?style=flat-square)
![Forks](https://img.shields.io/badge/Forks-63-orange?style=flat-square)
![Watching](https://img.shields.io/badge/Watching-8-yellow?style=flat-square)
![Countries](https://img.shields.io/badge/Countries-20-informational?style=flat-square)

| Week | Stars | Forks | Watching | Contributors | Social Views | Countries | Issues Closed | Code Audits |
|------|------:|------:|---------:|-------------:|-------------:|----------:|--------------:|------------:|
| 2026-W42 | 50 | 58 | 8 | 53 | 30K+ total | 20 | 123 | 7 total |
| 2026-W43 | 51 | 63 | 8 | 54 | 30K+ total | 20 | 28 | 7 total |
"""


def _site(root: Path, readme=README, roadmap=ROADMAP, metrics=METRICS) -> Path:
    (root / "README.md").write_text(readme, encoding="utf-8")
    (root / "ROADMAP.md").write_text(roadmap, encoding="utf-8")
    (root / "METRICS.md").write_text(metrics, encoding="utf-8")
    return root


def test_matching_figures_pass(tmp_path):
    assert check.check(_site(tmp_path)) == []


def test_a_changed_traction_figure_names_every_place_that_disagrees(tmp_path):
    problems = check.check(_site(tmp_path, roadmap=ROADMAP.replace("| 63 |", "| 58 |")))
    assert len(problems) == 1
    assert problems[0].startswith("forks disagree")
    assert "ROADMAP.md" in problems[0] and "says 58" in problems[0]
    assert "README.md (Forks) says 63" in problems[0] and "METRICS.md (badge Forks) says 63" in problems[0]


def test_only_the_newest_weekly_row_is_compared(tmp_path):
    # W42 says 50 stars; that is history, not a disagreement.
    assert check.check(_site(tmp_path)) == []
    stale = METRICS.replace("| 2026-W43 | 51 |", "| 2026-W43 | 52 |")
    assert any(p.startswith("stars disagree") and "W43" in p for p in check.check(_site(tmp_path, metrics=stale)))


def test_each_weekly_figure_reports_a_metrics_disagreement(tmp_path):
    latest = "| 2026-W43 | 51 | 63 | 8 | 54 | 30K+ total | 20 | 28 | 7 total |"
    cases = (
        (1, "stars", "52"),
        (2, "forks", "64"),
        (3, "watching", "9"),
        (4, "contributors", "55"),
        (5, "social", "31K+ total"),
        (6, "countries", "21"),
        (8, "audits", "8"),
    )

    for column, figure, value in cases:
        cells = latest.strip("|").split("|")
        cells[column] = f" {value} "
        metrics = METRICS.replace(latest, "|" + "|".join(cells) + "|")
        problems = check.check(_site(tmp_path, metrics=metrics))

        assert any(
            problem.startswith(f"{figure} disagree")
            and "METRICS.md (latest weekly row, 2026-W43)" in problem
            for problem in problems
        ), figure


def test_readme_external_contributors_is_expected_one_below_the_total(tmp_path):
    assert check.check(_site(tmp_path)) == []
    problems = check.check(_site(tmp_path, readme=README.replace("| 53 |", "| 54 |")))
    assert any(p.startswith("contributors disagree") for p in problems)


def test_social_reach_text_is_compared_too(tmp_path):
    problems = check.check(_site(tmp_path, readme=README.replace("30K+", "27K+")))
    assert any(p.startswith("social disagree") for p in problems)


def test_completed_item_count_must_match_the_checked_lines(tmp_path):
    assert check.completed_items(README) == (2, 2)
    problems = check.check(_site(tmp_path, readme=README.replace("Show 2", "Show 3")))
    assert problems == ["README.md: 'Show 3 completed items' but the section has 2 '- [x]' lines"]


def test_missing_rows_are_reported_not_ignored(tmp_path):
    problems = check.check(_site(tmp_path, roadmap="no table here\n"))
    assert "ROADMAP.md: no 'Current traction' table found" in problems


def test_the_real_repo_agrees():
    assert check.check() == []


def test_readme_missing_traction_row_is_reported():
    text = README.replace("| GitHub Stars | 51 |\n", "")

    observations, problems = check.readme_observations(text)

    assert not any(figure == "stars" for figure, _, _ in observations)
    assert problems == ["README.md: no Traction table row for 'GitHub Stars'"]


def test_roadmap_header_without_a_data_row_is_reported():
    text = check.ROADMAP_HEADER + "\n|---|---|---|---|---|---|---|\n"

    assert check.roadmap_observations(text) == (
        [],
        ["ROADMAP.md: no 'Current traction' table found"],
    )


def test_metrics_missing_badges_and_weekly_rows_are_reported():
    observations, problems = check.metrics_observations("no metrics here\n")

    assert observations == []
    assert problems == [
        "METRICS.md: no Stars badge",
        "METRICS.md: no Contributors badge",
        "METRICS.md: no Forks badge",
        "METRICS.md: no Watching badge",
        "METRICS.md: no Countries badge",
        "METRICS.md: no weekly row found",
    ]


def test_weekly_row_skips_empty_and_dash_cells():
    incomplete = METRICS.replace(
        "| 2026-W43 | 51 | 63 | 8 | 54 | 30K+ total | 20 | 28 | 7 total |",
        "| 2026-W43 | 51 | - |  | 54 | 30K+ total | 20 | 28 | 7 total |",
    )
    observations, problems = check.metrics_observations(incomplete)

    assert problems == []
    weekly = [item for item in observations if "latest weekly row" in item[1]]
    assert {figure for figure, _, _ in weekly} == {
        "stars",
        "contributors",
        "social",
        "countries",
        "issues_closed",
        "audits",
    }


def test_truncated_weekly_row_keeps_available_figures():
    text = "| 2026-W43 | 51 |\n"

    observations, problems = check.metrics_observations(text)

    assert problems == [
        "METRICS.md: no Stars badge",
        "METRICS.md: no Contributors badge",
        "METRICS.md: no Forks badge",
        "METRICS.md: no Watching badge",
        "METRICS.md: no Countries badge",
    ]
    assert observations == [("stars", "METRICS.md (latest weekly row, 2026-W43)", "51")]


def test_completed_items_counts_until_end_of_file_without_details_closer():
    text = "Show 2 completed items\n- [x] One\n- [x] Two\n"

    assert check.completed_items(text) == (2, 2)


def test_check_reports_missing_completed_items_summary(tmp_path):
    problems = check.check(
        _site(tmp_path, readme="README without a completed-items section")
    )

    assert "README.md: no 'Show N completed items' summary found" in problems


def test_main_reports_success_and_failure(monkeypatch, capsys):
    monkeypatch.setattr(check, "check", lambda: [])
    assert check.main() == 0
    assert "Traction figures agree" in capsys.readouterr().out

    monkeypatch.setattr(check, "check", lambda: ["stars disagree"])
    assert check.main() == 1
    assert "stars disagree" in capsys.readouterr().err


def test_script_entry_point_exits_with_the_checker_result(monkeypatch):
    import runpy

    monkeypatch.setattr("sys.argv", ["check_traction.py"])

    try:
        runpy.run_path(str(Path(check.__file__)), run_name="__main__")
    except SystemExit as exc:
        assert exc.code == 0
    else:
        raise AssertionError("script entry point did not exit")


LIVE = {"stars": 51, "forks": 63, "watching": 8, "contributors": 54, "issues_closed": 28}


def _observations(tmp_path, **overrides):
    return check.collect(_site(tmp_path, **overrides))[0]


def test_live_figures_that_match_report_nothing(tmp_path):
    assert check.live_differences(_observations(tmp_path), LIVE) == []


def test_live_names_every_place_that_differs_from_github(tmp_path):
    # the files agree with each other (51 stars everywhere) and are still one behind GitHub (#1148)
    messages = check.live_differences(_observations(tmp_path), {**LIVE, "stars": 53})
    assert messages and all(m.startswith("stars: ") and m.endswith("GitHub says 53") for m in messages)
    assert any("README.md (GitHub Stars) says 51" in m for m in messages)
    assert any("ROADMAP.md" in m for m in messages) and any("METRICS.md (badge Stars)" in m for m in messages)
    assert any("latest weekly row, 2026-W43" in m for m in messages)


def test_live_ignores_figures_github_cannot_supply(tmp_path):
    messages = check.live_differences(_observations(tmp_path), {"stars": 51})
    assert messages == []
    assert check.live_differences([("social", "README.md", "30K+")], {"social": 1}) == []


def test_live_reports_a_weekly_issues_closed_mismatch(tmp_path):
    messages = check.live_differences(_observations(tmp_path), {**LIVE, "issues_closed": 29})

    assert messages == [
        "issues_closed: METRICS.md (latest weekly row, 2026-W43) says 28, GitHub says 29"
    ]


def test_latest_metrics_iso_week_uses_monday_sunday_and_crosses_year_boundaries():
    assert check.latest_metrics_week(METRICS) == "2026-W43"
    assert check.iso_week_bounds("2026-W43") == ("2026-10-19", "2026-10-25")
    assert check.iso_week_bounds("2026-W01") == ("2025-12-29", "2026-01-04")
    assert check.iso_week_bounds("2020-W53") == ("2020-12-28", "2021-01-03")


def test_iso_week_bounds_rejects_malformed_or_nonexistent_weeks():
    import pytest

    for week in ("2026-W1", "2026-W54", "not-a-week"):
        with pytest.raises(ValueError, match="not a valid ISO year-week"):
            check.iso_week_bounds(week)


def test_fetch_live_counts_the_weeks_issues_through_fetch_issues_closed_and_fails_when_it_cannot(monkeypatch):
    import json
    from types import SimpleNamespace

    monkeypatch.setattr(check.shutil, "which", lambda command: "/usr/bin/gh")
    replies = [{"stargazers_count": 51, "forks_count": 63, "subscribers_count": 8},
               [[{"login": "person"}, {"login": "helper[bot]", "type": "Bot"}]]]
    calls = []

    def run(command, **kwargs):
        calls.append(command)
        return SimpleNamespace(returncode=0, stdout=json.dumps(replies[len(calls) - 1]))

    monkeypatch.setattr(subprocess, "run", run)
    seen = []
    monkeypatch.setattr(check, "fetch_issues_closed", lambda bounds, repo=check.REPO: seen.append(bounds) or 28)
    live = check.fetch_live(week_bounds=("2026-10-19", "2026-10-25"))
    assert live == {"stars": 51, "forks": 63, "watching": 8, "contributors": 1, "issues_closed": 28}
    assert seen == [("2026-10-19", "2026-10-25")]
    calls.clear()
    monkeypatch.setattr(check, "fetch_issues_closed", lambda bounds, repo=check.REPO: None)
    assert check.fetch_live(week_bounds=("2026-10-19", "2026-10-25")) is None                  # no count: no figures


def test_main_live_data_fails_on_a_stale_figure_and_passes_when_current(tmp_path, monkeypatch, capsys):
    import json
    _site(tmp_path)
    original_check, original_collect = check.check, check.collect
    monkeypatch.setattr(check, "check", lambda root=tmp_path: original_check(root))
    monkeypatch.setattr(check, "collect", lambda root=tmp_path: original_collect(root))
    live = tmp_path / "live.json"

    live.write_text(json.dumps(LIVE), encoding="utf-8")
    assert check.main(["--live-data", str(live)]) == 0
    assert "and with GitHub." in capsys.readouterr().out

    live.write_text(json.dumps({**LIVE, "issues_closed": 29}), encoding="utf-8")
    assert check.main(["--live-data", str(live)]) == 1
    assert "issues_closed: METRICS.md (latest weekly row, 2026-W43) says 28, GitHub says 29" in capsys.readouterr().err

    legacy_live = {key: value for key, value in LIVE.items() if key != "issues_closed"}
    live.write_text(json.dumps(legacy_live), encoding="utf-8")
    assert check.main(["--live-data", str(live)]) == 2
    assert "must include an integer issues_closed count" in capsys.readouterr().err

    live.write_text(json.dumps({**LIVE, "stars": 52}), encoding="utf-8")
    assert check.main(["--live-data", str(live)]) == 1
    assert "stars: README.md (GitHub Stars) says 51, GitHub says 52" in capsys.readouterr().err


def test_live_without_gh_is_an_error_not_a_pass(monkeypatch, capsys):
    monkeypatch.setattr(check, "fetch_live", lambda repo=check.REPO, week_bounds=None: None)
    assert check.main(["--live"]) == 2
    assert "could not fetch GitHub figures" in capsys.readouterr().err


def test_skip_figure_leaves_issues_closed_out_of_the_live_comparison(tmp_path, monkeypatch, capsys):
    # #1324: on a push the row counts issues the pushed commits close, which GitHub closes a moment later
    import json
    _site(tmp_path)
    original_check, original_collect = check.check, check.collect
    monkeypatch.setattr(check, "check", lambda root=tmp_path: original_check(root))
    monkeypatch.setattr(check, "collect", lambda root=tmp_path: original_collect(root))
    live = tmp_path / "live.json"

    live.write_text(json.dumps({**LIVE, "issues_closed": 2}), encoding="utf-8")        # the row says 28, GitHub still says 2
    assert check.main(["--live-data", str(live)]) == 1
    assert "issues_closed" in capsys.readouterr().err
    assert check.main(["--live-data", str(live), "--skip-figure", "issues_closed"]) == 0

    live.write_text(json.dumps({**LIVE, "stars": 52}), encoding="utf-8")               # no issues_closed needed when skipped
    assert check.main(["--live-data", str(live), "--skip-figure", "issues_closed"]) == 1
    assert "stars: README.md (GitHub Stars) says 51, GitHub says 52" in capsys.readouterr().err


def test_skip_figure_takes_only_known_figures(capsys):
    import pytest
    with pytest.raises(SystemExit):
        check.main(["--skip-figure", "social"])
    capsys.readouterr()


def test_the_traction_workflow_skips_issues_closed_on_a_push_only():
    from pathlib import Path
    text = (Path(check.__file__).resolve().parent.parent / ".github" / "workflows" / "traction-live.yml").read_text(encoding="utf-8")
    assert 'if [ "$GITHUB_EVENT_NAME" = "push" ]; then args="--live --skip-figure issues_closed"; fi' in text
    assert 'args="--live"' in text and "check_traction.py $args" in text


def _live_site(tmp_path, monkeypatch):
    _site(tmp_path)
    original_check, original_collect = check.check, check.collect
    monkeypatch.setattr(check, "check", lambda root=tmp_path: original_check(root))
    monkeypatch.setattr(check, "collect", lambda root=tmp_path: original_collect(root))
    live = tmp_path / "live.json"
    return live


def test_the_previous_weekly_row_is_found_and_none_without_a_second_row_or_a_plain_number():
    # #1376: the W47 row stayed at 22 issues closed while GitHub said 33, because only the newest row was read
    assert check.previous_metrics_row(METRICS) == ("2026-W42", 123)
    one_row = METRICS.split("| 2026-W42")[0] + "| 2026-W43 | 51 | 63 | 8 | 54 | 30K+ total | 20 | 28 | 7 total |\n"
    assert check.previous_metrics_row(one_row) is None
    assert check.previous_metrics_row(METRICS.replace("| 123 |", "| many |")) is None
    assert check.previous_metrics_row("no table") is None


def test_a_differing_previous_row_names_the_week_both_numbers_and_the_fix():
    assert check.previous_row_differences(METRICS, 123) == []
    assert check.previous_row_differences(METRICS, None) == []                      # a failed call is skipped, not an error
    assert check.previous_row_differences("no table", 5) == []
    message, = check.previous_row_differences(METRICS, 130)
    assert message == ("issues_closed: METRICS.md (previous weekly row, 2026-W42) says 123, GitHub says 130; "
                       "fix it with python3 scripts/draft_metrics_row.py --row 2026-W42 --only-issues-closed --apply")


def test_main_compares_the_previous_row_from_saved_data_and_skips_it_when_the_data_lacks_it(tmp_path, monkeypatch, capsys):
    import json
    live = _live_site(tmp_path, monkeypatch)
    live.write_text(json.dumps({**LIVE, "previous_issues_closed": 123}), encoding="utf-8")
    assert check.main(["--live-data", str(live)]) == 0
    live.write_text(json.dumps({**LIVE, "previous_issues_closed": 130}), encoding="utf-8")
    assert check.main(["--live-data", str(live)]) == 1
    assert "previous weekly row, 2026-W42) says 123, GitHub says 130" in capsys.readouterr().err
    live.write_text(json.dumps(LIVE), encoding="utf-8")
    assert check.main(["--live-data", str(live)]) == 0 and "could not count" not in capsys.readouterr().err
    live.write_text(json.dumps({**LIVE, "previous_issues_closed": "x"}), encoding="utf-8")
    assert check.main(["--live-data", str(live)]) == 0


def test_skipping_issues_closed_skips_the_previous_row_too(tmp_path, monkeypatch, capsys):
    import json
    live = _live_site(tmp_path, monkeypatch)
    live.write_text(json.dumps({**LIVE, "issues_closed": 2, "previous_issues_closed": 999}), encoding="utf-8")
    assert check.main(["--live-data", str(live), "--skip-figure", "issues_closed"]) == 0


def test_a_live_run_counts_the_previous_week_with_one_search_and_a_failed_search_is_a_note(tmp_path, monkeypatch, capsys):
    live = _live_site(tmp_path, monkeypatch)
    live.write_text("{}", encoding="utf-8")
    asked = []
    monkeypatch.setattr(check, "fetch_live", lambda repo=check.REPO, week_bounds=None: dict(LIVE))
    monkeypatch.setattr(check, "fetch_issues_closed", lambda bounds, repo=check.REPO: asked.append(bounds) or 130)
    assert check.main(["--live"]) == 1
    assert asked == [("2026-10-12", "2026-10-18")] and "previous weekly row, 2026-W42) says 123, GitHub says 130" in capsys.readouterr().err
    monkeypatch.setattr(check, "fetch_issues_closed", lambda bounds, repo=check.REPO: None)
    assert check.main(["--live"]) == 0
    assert "could not count the issues closed in 2026-W42; its row was not compared" in capsys.readouterr().err


def test_fetch_issues_closed_uses_the_shared_count_prints_its_note_and_needs_gh(monkeypatch, capsys):
    monkeypatch.setattr(check.shutil, "which", lambda command: "/usr/bin/gh")
    seen = []
    monkeypatch.setattr(check, "closed_issue_count", lambda start, end, repo: seen.append((start, end, repo)) or (33, "note: search says 2"))
    assert check.fetch_issues_closed(("2026-11-16", "2026-11-22")) == 33
    assert seen == [("2026-11-16", "2026-11-22", "yakew7/Fair-Code")] and "note: search says 2" in capsys.readouterr().err
    monkeypatch.setattr(check, "closed_issue_count", lambda start, end, repo: (None, None))
    assert check.fetch_issues_closed(("2026-11-16", "2026-11-22")) is None
    monkeypatch.setattr(check.shutil, "which", lambda command: None)
    assert check.fetch_issues_closed(("2026-11-16", "2026-11-22")) is None


def test_main_counts_this_week_and_the_previous_one_in_one_prefetch(tmp_path, monkeypatch, capsys):
    # #1410
    live = _live_site(tmp_path, monkeypatch)
    live.write_text("{}", encoding="utf-8")
    monkeypatch.setattr(check.shutil, "which", lambda command: "/usr/bin/gh")
    walks = []
    monkeypatch.setattr(check, "prefetch_issue_counts", REAL_PREFETCH)
    monkeypatch.setattr(check, "closed_issue_counts", lambda ranges, repo: walks.append(list(ranges)) or ({r: (28 if r[0] == "2026-10-19" else 123) for r in ranges}, []))
    monkeypatch.setattr(subprocess, "run", lambda command, **kw: __import__("types").SimpleNamespace(returncode=0, stdout=__import__("json").dumps(
        {"stargazers_count": 51, "forks_count": 63, "subscribers_count": 8} if command[2].endswith("Fair-Code") else [[{"login": f"p{i}"} for i in range(54)]])))
    assert check.main(["--live"]) == 0
    assert walks == [[("2026-10-19", "2026-10-25"), ("2026-10-12", "2026-10-18")]]            # both weeks, one walk
    assert check.PREFETCHED[("2026-10-12", "2026-10-18")] == 123


def _rows(*weeks):
    head = "| Week | Stars | Forks | Watching | Contributors | Social Views | Countries | Issues Closed | Code Audits |\n|---|--:|--:|--:|--:|--:|--:|--:|--:|\n"
    return head + "".join(f"| {w} | 51 | 63 | 8 | 54 | 30K+ total | 20 | 28 | 7 total |\n" for w in weeks)


def test_consecutive_rows_have_no_findings_and_a_baseline_suffix_is_accepted():
    # #1411: W49 was missing and nothing noticed until a later sweep
    assert check.weekly_row_findings(_rows("2026-W26 (baseline)", "2026-W27", "2026-W28")) == ([], [])
    assert check.weekly_row_findings("no table") == ([], []) and check.weekly_row_findings(_rows("2026-W40")) == ([], [])


def test_a_recent_gap_is_a_note_across_a_year_boundary_and_names_every_skipped_week():
    errors, notes = check.weekly_row_findings(_rows("2026-W51", "2026-W53", "2027-W03"))
    assert errors == [] and len(notes) == 2
    assert "no weekly row for 2026-W52 (between 2026-W51 and 2026-W53)" in notes[0]
    assert "no weekly row for 2027-W01, 2027-W02 (between 2026-W53 and 2027-W03)" in notes[1] and "or say in a note why there is none" in notes[1]


def test_a_duplicate_week_and_a_row_out_of_order_are_errors():
    errors, notes = check.weekly_row_findings(_rows("2026-W40", "2026-W41", "2026-W41", "2026-W43", "2026-W42"))
    assert errors == ["METRICS.md: the weekly row 2026-W41 appears twice",
                      "METRICS.md: the weekly row 2026-W42 comes after 2026-W43; the rows must be in week order"]
    assert len(notes) == 1 and "2026-W42" in notes[0]                                  # W41 to W43 is a gap too


def test_old_history_is_not_nagged_about_and_only_the_newest_rows_get_gap_notes():
    old = _rows("2026-W01", "2026-W05", *[f"2026-W{n:02d}" for n in range(10, 20)])
    errors, notes = check.weekly_row_findings(old)
    assert errors == [] and notes == []                                               # the W01 to W05 and W05 to W10 gaps are old
    recent = _rows(*[f"2026-W{n:02d}" for n in range(10, 18)], "2026-W19")
    assert len(check.weekly_row_findings(recent)[1]) == 1


def _metrics_with(*weeks):
    return METRICS.split("| Week")[0] + _rows(*weeks)


def test_check_fails_for_a_duplicate_week_but_not_for_a_gap(tmp_path):
    _site(tmp_path, metrics=_metrics_with("2026-W41", "2026-W41"))
    assert any("the weekly row 2026-W41 appears twice" in problem for problem in check.check(tmp_path))
    _site(tmp_path, metrics=_metrics_with("2026-W41", "2026-W44"))
    assert not any("weekly row" in problem for problem in check.check(tmp_path))                 # a gap is a note, never a failure


def test_main_prints_a_gap_as_a_note_on_stderr_and_still_exits_0(tmp_path, monkeypatch, capsys):
    _site(tmp_path, metrics=_metrics_with("2026-W41", "2026-W44"))
    original_check, original_collect = check.check, check.collect
    monkeypatch.setattr(check, "check", lambda root=tmp_path: original_check(root))
    monkeypatch.setattr(check, "collect", lambda root=tmp_path: original_collect(root))
    assert check.main([]) == 0
    captured = capsys.readouterr()
    assert "note: METRICS.md: no weekly row for 2026-W42, 2026-W43" in captured.err and "agree across README.md" in captured.out


def test_a_carried_over_figure_with_a_star_in_the_newest_row_is_compared_as_its_number(tmp_path):
    # #1414: a row added with --fill-gap marks the figures it carries over; the check must not read `51*` as a different figure
    marked = METRICS.replace("| 2026-W43 | 51 | 63 | 8 | 54 |", "| 2026-W43 | 51* | 63* | 8* | 54* |")
    _site(tmp_path, metrics=marked)
    assert check.check(tmp_path) == []
    found, _ = check.metrics_observations(marked)
    assert ("stars", "METRICS.md (latest weekly row, 2026-W43)", "51") in found
