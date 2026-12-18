"""tests/known-nonconvergence.json names real audits, strategies and models (#1384).

`faircode benchmark --expect-nonconvergence` matches each stopped fit by `audit/strategy/model` with the audit being the `name:` in its
audit.yaml. This is the fast check: the convergence test that reads the same file is marked slow, and a dead or misspelled entry
would make the flag report a real stop as unexpected (the first version of the file used folder names, which no run ever reports).
"""
from pathlib import Path

import pytest

pytest.importorskip("yaml", reason="the benchmark harness needs the optional benchmark extra")
pytest.importorskip("sklearn", reason="the benchmark harness needs the optional benchmark extra")
pytest.importorskip("fairlearn", reason="the benchmark harness needs the optional benchmark extra")

import yaml  # noqa: E402

from faircode.benchmark import load_expected_nonconvergence  # noqa: E402
from faircode.models import MODEL_FAMILIES  # noqa: E402
from faircode.strategies import STRATEGIES  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
KNOWN = Path(__file__).resolve().parent / "known-nonconvergence.json"


def manifest_names():
    return {yaml.safe_load(path.read_text(encoding="utf-8"))["name"] for path in ROOT.glob("*/audit.yaml")}


def unknown_parts(entries, audits, strategies, models):
    """The entries whose audit, strategy or model is not one of the given names, each with what is wrong."""
    problems = []
    for entry in sorted(entries):
        audit, strategy, model = entry.split("/")
        for kind, value, valid in (("audit", audit, audits), ("strategy", strategy, strategies), ("model", model, models)):
            if value not in valid:
                problems.append(f"{entry}: no {kind} named {value!r} (the {kind}s are {', '.join(sorted(valid))})")
    return problems


def test_every_entry_names_a_real_audit_strategy_and_model():
    entries = load_expected_nonconvergence(KNOWN)
    assert entries, "the list is empty"
    problems = unknown_parts(entries, manifest_names(), set(STRATEGIES), set(MODEL_FAMILIES))
    assert problems == [], "\n".join(problems)


def test_the_file_has_no_duplicates_and_uses_manifest_names_not_folder_names():
    import json
    listed = json.loads(KNOWN.read_text(encoding="utf-8"))["combinations"]
    assert len(listed) == len(set(listed)), "an entry is listed twice"
    folders = {path.parent.name for path in ROOT.glob("*/audit.yaml")}
    assert not any(entry.split("/")[0] in folders - manifest_names() for entry in listed)       # "German Credit Lending" is a folder, not a name


def test_a_misspelled_audit_strategy_or_model_is_reported_with_the_valid_names():
    audits, strategies, models = {"toy"}, {"baseline", "unawareness"}, {"logistic_regression"}
    assert unknown_parts({"toy/baseline/logistic_regression"}, audits, strategies, models) == []
    problems = unknown_parts({"Toy/baseline/logistic_regression", "toy/baselin/logistic_regression", "toy/baseline/logistic"},
                             audits, strategies, models)
    assert len(problems) == 3
    assert problems[0] == "Toy/baseline/logistic_regression: no audit named 'Toy' (the audits are toy)"
    assert any("no strategy named 'baselin'" in p and "baseline, unawareness" in p for p in problems)
    assert any("no model named 'logistic'" in p for p in problems)


def test_the_real_list_matches_what_a_run_reports_for_the_toy_shape(tmp_path):
    # the same shape the CLI builds from `diagnostics`: manifest name / strategy / model
    from faircode.benchmark import nonconvergence_against
    diagnostics = [{"audit": "german_credit_lending", "strategy": "baseline", "model": "logistic_regression", "convergence_warnings": 4},
                   {"audit": "compas", "strategy": "baseline", "model": "logistic_regression", "convergence_warnings": 0}]
    assert nonconvergence_against(diagnostics, load_expected_nonconvergence(KNOWN)) == ([], [])


def _convergence_section():
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    return readme.split("#### Convergence warnings", 1)[1].split("**Layer 3", 1)[0]


def test_the_readme_example_line_names_the_audit_the_way_a_run_prints_it():
    # #1403: the example showed the folder name; convergence_summary prints the manifest name
    import re
    example = re.search(r"for example `([^`:]+): \d+ of \d+ combinations had a fit stop at max_iter", _convergence_section())
    assert example is not None, "the Convergence warnings section lost its example line"
    assert example.group(1) in manifest_names(), f"{example.group(1)!r} is not the name: of any audit.yaml"
    assert example.group(1) not in {path.parent.name for path in ROOT.glob("*/audit.yaml")}          # not a folder name


def test_the_readme_says_which_name_it_uses_and_the_summary_really_prints_it():
    from faircode.benchmark import convergence_summary
    section = _convergence_section()
    assert "named by the `name:` of its `audit.yaml`" in section and "known-nonconvergence.json" in section and "PROVENANCE.json" in section
    line, = convergence_summary([{"audit": "german_credit_lending", "strategy": "baseline", "model": "logistic_regression", "convergence_warnings": 2}])
    assert line.startswith("german_credit_lending: 1 of 1 combinations had a fit stop at max_iter")


def test_the_old_wording_would_fail_the_example_check():
    audits = manifest_names()
    assert "German Credit Lending" not in audits and "german_credit_lending" in audits
