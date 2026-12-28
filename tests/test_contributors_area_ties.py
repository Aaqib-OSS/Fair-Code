"""Which area row a tie goes to and how the stub says so (#1400)."""
import json

from contributors_helpers import AREA_DOC_TABLE, _stub_site, pr, script


TIE_NAMES = ["Contributor tooling & docs", "Tests", "Audits"]
TIE_RULES = [("tests/", "Tests"), ("scripts/", "Contributor tooling & docs"), ("COMPAS/", "Audits")]


def _files(*paths):
    return [dict(pr(1, "dave", "2026-11-01"), files=list(paths))]


def test_a_tie_with_tests_goes_to_the_row_of_the_change_itself_even_when_the_tests_rule_comes_first():
    # #1400: a script change and its test tied one to one and the person was suggested for Tests (#1378, #1379)
    prs = _files("scripts/check_external_links.py", "tests/test_check_external_links.py")
    assert script.suggest_area("dave", prs, TIE_NAMES, TIE_RULES) == ("Contributor tooling & docs", 1)
    assert script.area_candidates("dave", prs, TIE_NAMES, TIE_RULES) == [("Contributor tooling & docs", 1), ("Tests", 1)]


def test_a_tests_only_pull_request_and_a_clear_majority_for_tests_still_get_tests():
    assert script.suggest_area("dave", _files("tests/a.py"), TIE_NAMES, TIE_RULES) == ("Tests", 1)
    prs = _files("tests/a.py", "tests/b.py", "scripts/x.py")
    assert script.suggest_area("dave", prs, TIE_NAMES, TIE_RULES) == ("Tests", 2)               # more files beat the tie-break


def test_the_other_ties_still_follow_the_rule_order_and_no_match_is_empty():
    prs = _files("scripts/x.py", "COMPAS/y.py")
    assert script.area_candidates("dave", prs, TIE_NAMES, TIE_RULES) == [("Contributor tooling & docs", 1), ("Audits", 1)]
    assert script.area_candidates("dave", _files("README.md"), TIE_NAMES, TIE_RULES) == [] and script.area_candidates("x", prs, TIE_NAMES, TIE_RULES) == []


def test_the_stub_note_lists_the_runners_up(tmp_path, capsys):
    base = _stub_site(tmp_path)
    (tmp_path / "CONTRIBUTORS.md").write_text(AREA_DOC_TABLE, encoding="utf-8")            # has both the Tests and the tooling rows
    prs = json.loads((tmp_path / "prs.json").read_text(encoding="utf-8"))
    for item in prs:
        if item["number"] == 110:
            item["files"] = ["scripts/check_external_links.py", "tests/test_check_external_links.py"]
    (tmp_path / "prs.json").write_text(json.dumps(prs), encoding="utf-8")
    assert script.main(base + ["--stub", "dave"]) == 0
    out = capsys.readouterr().out
    assert "dave: Contributor tooling & docs (1 changed file(s)); also matched: Tests (1 changed file(s))" in out


def test_the_tie_break_rows_come_from_the_json_file_and_the_committed_list_is_tests():
    # #1408: the rows that lose a tie were a Python tuple while everything else about areas is data
    assert script.load_tie_last() == ["Tests"] and script.TIE_LAST == ["Tests"]
    prs = _files("scripts/check_external_links.py", "tests/test_check_external_links.py")
    assert script.area_candidates("dave", prs, TIE_NAMES, TIE_RULES, tie_last=[])[0] == ("Tests", 1)       # an empty list: the rule order decides
    assert script.area_candidates("dave", prs, TIE_NAMES, TIE_RULES, tie_last=["Contributor tooling & docs"])[0] == ("Tests", 1)


def test_load_tie_last_validates_and_tolerates_a_missing_file_or_key(tmp_path):
    import pytest
    assert script.load_tie_last(tmp_path / "missing.json") == []
    path = tmp_path / "areas.json"
    path.write_text(json.dumps({"rules": []}))
    assert script.load_tie_last(path) == []
    path.write_text(json.dumps({"tie_last": [" Tests ", "Docs"]}))
    assert script.load_tie_last(path) == ["Tests", "Docs"]
    for bad in ("Tests", [1], [""], {"a": 1}):
        path.write_text(json.dumps({"tie_last": bad}))
        with pytest.raises(ValueError, match="tie_last must be a list of area row names"):
            script.load_tie_last(path)


def test_a_tie_last_name_that_is_not_a_row_of_the_table_is_reported_like_a_rule_with_a_missing_area():
    problems = script.area_rule_problems(AREA_DOC_TABLE, rules=[], tie_last=["Tests", "Tests and CI"])
    assert problems == ["contributors-areas.json: tie_last names the area 'Tests and CI', which is not a row of the Contributions by area table"]
    assert script.area_rule_problems(AREA_DOC_TABLE, rules=[], tie_last=["tests"]) == []                    # case does not matter, as for rules
    assert script.area_rule_problems("no table", rules=[], tie_last=["Nowhere"]) == []


def test_the_committed_tie_last_rows_exist_in_the_real_table():
    text = (script.ROOT / "CONTRIBUTORS.md").read_text(encoding="utf-8")
    assert script.area_rule_problems(text) == []
