"""scripts/check_area_rules.py: the area rules against the tracked files, in make lint and a pre-commit hook (#1415)."""
import importlib
import re
from pathlib import Path

script = importlib.import_module("scripts.check_area_rules")
ROOT = Path(__file__).resolve().parent.parent
RULES = [("tests/", "Tests"), ("scripts/", "Tooling"), (".html", "Website")]


def test_the_real_repository_agrees_with_its_rules():
    # the same three checks the full suite made, now also in make lint and the hooks
    files = script.tracked_files()
    if not files:
        import pytest
        pytest.skip("no git checkout")
    assert script.area_rule_problems_for(files, script.load_area_rules(), script.load_default_ok(), script.load_area_keep()) == []


def test_a_new_top_level_file_with_no_rule_fails_with_the_explain_area_hint():
    # #1415: the website update added about.html, PRODUCT.md and .impeccable/ and only the full suite noticed
    files = ["tests/a.py", "scripts/b.py", "about.html", "PRODUCT.md", ".impeccable/config.json", "README.md"]
    problems = script.area_rule_problems_for(files, RULES, ["README.md"])
    tops = sorted(p.split(":")[0] for p in problems if "no area rule matches" in p)
    assert tops == [".impeccable", "PRODUCT.md"]                                        # about.html matches .html, README.md is default_ok
    assert all("--explain-area" in p and "default_ok" in p for p in problems if p.startswith(("PRODUCT.md", ".impeccable")))


def test_a_default_ok_entry_that_is_gone_or_also_has_a_rule_is_reported():
    files = ["tests/a.py", "scripts/b.py", "README.md"]
    rules = [*RULES, (".md", "Docs")]
    problems = script.area_rule_problems_for(files, rules, ["OLD.md", "README.md"], {".html": "planned"})
    assert "default_ok lists OLD.md, which is no longer tracked: remove it from scripts/contributors-areas.json" in problems
    assert "default_ok lists README.md, which also has an area rule: keep only one of them" in problems
    assert len(problems) == 2


def test_a_rule_that_matches_nothing_is_reported_unless_it_is_kept_with_a_reason():
    files = ["tests/a.py", "README.md"]
    assert any("the rule for 'scripts/'" in p for p in script.area_rule_problems_for(files, RULES, ["README.md"]))
    kept = script.area_rule_problems_for(files, RULES, ["README.md"], {"scripts/": "planned", ".html": "planned"})
    assert kept == []


def test_main_prints_the_problems_and_exits_1_or_says_ok(monkeypatch, capsys):
    monkeypatch.setattr(script, "tracked_files", lambda root=script.ROOT: ["weird.bin"])
    monkeypatch.setattr(script, "load_area_rules", lambda: RULES)
    monkeypatch.setattr(script, "load_default_ok", lambda: [])
    monkeypatch.setattr(script, "load_area_keep", lambda: {"tests/": "x", "scripts/": "x", ".html": "x"})
    assert script.main() == 1
    out = capsys.readouterr().out
    assert "  - weird.bin: no area rule matches it" in out and "1 problem(s) in scripts/contributors-areas.json" in out
    monkeypatch.setattr(script, "tracked_files", lambda root=script.ROOT: ["tests/a.py", "scripts/b.py", "x.html"])
    monkeypatch.setattr(script, "load_area_keep", lambda: {})
    assert script.main() == 0 and capsys.readouterr().out.startswith("OK: every tracked top-level path of 3 files")
    monkeypatch.setattr(script, "tracked_files", lambda root=script.ROOT: [])
    assert script.main() == 0 and "not a git checkout" in capsys.readouterr().out


def test_make_lint_and_a_pre_commit_hook_run_it_on_every_commit():
    recipe = (ROOT / "Makefile").read_text(encoding="utf-8").split("\nlint:", 1)[1].split("\naudits:", 1)[0]
    assert "$(PY) scripts/check_area_rules.py" in recipe
    hooks = (ROOT / ".pre-commit-config.yaml").read_text(encoding="utf-8")
    block = hooks.split("id: check-area-rules", 1)[1].split("- id:", 1)[0]
    assert "entry: python3 scripts/check_area_rules.py" in block and re.search(r"files: '\.\*'", block) and "pass_filenames: false" in block
