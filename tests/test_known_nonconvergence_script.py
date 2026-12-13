"""scripts/known_nonconvergence.py derives the known-nonconvergence list from PROVENANCE.json (#1386)."""
import importlib
import json

import pytest

script = importlib.import_module("scripts.known_nonconvergence")


def t(audit, strategy, warnings=None, model="logistic_regression"):
    item = {"audit": audit, "strategy": strategy, "model": model, "seconds": 1.0}
    if warnings is not None:
        item["convergence_warnings"] = warnings
    return item


def results(tmp_path, *runs):
    (tmp_path / "PROVENANCE.json").write_text(json.dumps({"schema": 1, "files": {}, "runs": [dict(description="r", timings=r) for r in runs]}),
                                             encoding="utf-8")
    return tmp_path


def test_the_combinations_with_warnings_are_listed_sorted(tmp_path):
    out = script.stopped_combinations(results(tmp_path, [t("b", "baseline", 3), t("a", "unawareness", 1), t("a", "baseline", 0)]))
    assert out == ["a/unawareness/logistic_regression", "b/baseline/logistic_regression"]


def test_each_audit_takes_its_newest_run_with_counts_so_a_merged_set_reads_as_a_whole(tmp_path):
    older = [t("a", "baseline", 5), t("b", "baseline", 2)]
    newer = [t("a", "baseline", 0)]                                       # a was rerun and converges now; b was not in that run
    out = script.stopped_combinations(results(tmp_path, older, newer))
    assert out == ["b/baseline/logistic_regression"]
    assert script.stopped_combinations(results(tmp_path, older, [t("c", "baseline", 1)])) == ["a/baseline/logistic_regression",
                                                                                              "b/baseline/logistic_regression",
                                                                                              "c/baseline/logistic_regression"]


def test_runs_without_counts_are_an_error_that_says_so_and_so_is_a_missing_file(tmp_path):
    with pytest.raises(ValueError, match="recorded convergence counts"):
        script.stopped_combinations(results(tmp_path, [t("a", "baseline")], []))
    with pytest.raises(ValueError, match="not found"):
        script.stopped_combinations(tmp_path / "nowhere")
    # a run with counts after one without is read; the one without is skipped
    assert script.stopped_combinations(results(tmp_path, [t("a", "baseline")], [t("a", "baseline", 2)])) == ["a/baseline/logistic_regression"]


def test_the_command_prints_writes_and_checks(tmp_path, capsys):
    (tmp_path / "r").mkdir()
    data = results(tmp_path / "r", [t("a", "baseline", 2)])
    known = tmp_path / "known.json"
    assert script.main([str(data)]) == 0
    assert json.loads(capsys.readouterr().out) == ["a/baseline/logistic_regression"]
    assert script.main([str(data), "--check", str(known)]) == 1                         # no file yet: everything is missing
    assert "missing from known.json: a/baseline/logistic_regression" in capsys.readouterr().out
    known.write_text(json.dumps({"_comment": "keep me", "combinations": ["old/baseline/logistic_regression"]}), encoding="utf-8")
    assert script.main([str(data), "--write", str(known)]) == 0 and "wrote 1 combination" in capsys.readouterr().out
    written = json.loads(known.read_text(encoding="utf-8"))
    assert written == {"_comment": "keep me", "combinations": ["a/baseline/logistic_regression"]}
    assert script.main([str(data), "--check", str(known)]) == 0 and "OK: known.json matches" in capsys.readouterr().out


def test_check_names_both_directions_of_the_difference(tmp_path, capsys):
    data = tmp_path / "r"
    data.mkdir()
    results(data, [t("a", "baseline", 2), t("a", "unawareness", 0)])
    known = tmp_path / "known.json"
    known.write_text(json.dumps(["a/unawareness/logistic_regression"]), encoding="utf-8")           # a bare list is accepted too
    assert script.main([str(data), "--check", str(known)]) == 1
    out = capsys.readouterr().out
    assert "missing from known.json: a/baseline/logistic_regression" in out
    assert "in known.json but converging in these results: a/unawareness/logistic_regression" in out and "differs from" in out


def test_unusable_data_is_exit_1_with_the_reason_on_stderr(tmp_path, capsys):
    assert script.main([str(tmp_path)]) == 1 and "not found" in capsys.readouterr().err
    data = tmp_path / "r"
    data.mkdir()
    results(data, [t("a", "baseline")])
    assert script.main([str(data)]) == 1 and "recorded convergence counts" in capsys.readouterr().err
    assert script.main([str(data), "--check", str(tmp_path / "missing.json")]) == 1


def test_the_committed_file_survives_a_render_unchanged():
    known = script.read_known(script.DEFAULT_FILE)
    assert "_comment" in known and len(known["combinations"]) == 12
    rendered = json.loads(script.render(known, known["combinations"]))
    assert rendered == known
