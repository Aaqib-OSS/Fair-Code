"""`check_contributors.py --mark-deleted` (#1381): the edits a deleted GitHub account needs."""
import pytest

from contributors_helpers import script


MARK_DOC = """# Contributors

**Snapshot:** 2026-10-24, covering everything merged through **PR #100**.

## Contributors

### Bob Builder - [@bob](https://github.com/bob)

**2 merged PRs · 4 commits · first merged 2026-06-01**

Built things with [@bob](https://github.com/bob)'s own words kept.

### [@carol](https://github.com/carol)

**1 merged PR · 3 commits · first merged 2026-06-02**

Text.

### `ghost-user` (account deleted)

**1 merged PR · 1 commit · first merged 2026-06-03**

---

## Contributions by area

| Area | Who |
|------|-----|
| **Audits** | [@bob](https://github.com/bob), [@carol](https://github.com/carol) |
| **Tests** (`tests/`) | [@carol](https://github.com/carol), [@yakew7](https://github.com/yakew7) |
| **Docs** | [@yakew7](https://github.com/yakew7) |
"""


def test_mark_deleted_rewrites_the_header_and_every_area_row_and_nothing_else():
    # #1381: three edits per deleted account, done by hand for nivedmahendran, bfs2021 and StudentSuite3
    text, rows = script.mark_deleted(MARK_DOC, "carol")
    assert rows == 2 and "### `carol` (account deleted)" in text
    assert "| **Audits** | [@bob](https://github.com/bob), `carol` (account deleted) |" in text
    assert "| **Tests** (`tests/`) | `carol` (account deleted), [@yakew7](https://github.com/yakew7) |" in text
    assert text.count("[@bob](https://github.com/bob)") == MARK_DOC.count("[@bob](https://github.com/bob)")      # nobody else changes
    assert [e["deleted"] for e in script.parse(text)[0]] == [False, True, True]


def test_a_header_with_a_name_keeps_the_name_and_prose_mentions_stay():
    text, rows = script.mark_deleted(MARK_DOC, "BOB")                       # case-insensitive login
    assert "### Bob Builder - `bob` (account deleted)" in text and rows == 1
    assert "Built things with [@bob](https://github.com/bob)'s own words kept." in text


def test_an_unknown_login_and_an_already_marked_one_are_refused():
    with pytest.raises(ValueError, match="nobody has no entry"):
        script.mark_deleted(MARK_DOC, "nobody")
    with pytest.raises(ValueError, match="ghost-user is already marked"):
        script.mark_deleted(MARK_DOC, "ghost-user")


def _mark(tmp_path, capsys, *extra, exists=None, monkeypatch=None):
    (tmp_path / "CONTRIBUTORS.md").write_text(MARK_DOC, encoding="utf-8")
    monkeypatch.setattr(script, "account_exists", exists or (lambda login: False))
    code = script.main(["--file", str(tmp_path / "CONTRIBUTORS.md"), "--mark-deleted", *extra])
    return code, capsys.readouterr().out, (tmp_path / "CONTRIBUTORS.md").read_text(encoding="utf-8")


def test_the_command_marks_several_logins_in_one_write_and_says_what_it_changed(tmp_path, capsys, monkeypatch):
    code, out, text = _mark(tmp_path, capsys, "bob", "carol", monkeypatch=monkeypatch)
    assert code == 0 and "bob (header and 1 area row), carol (header and 2 area rows)" in out
    assert "[@bob]" not in text.split("## Contributions by area")[1] and "`carol` (account deleted)" in text


def test_an_account_that_still_exists_is_refused_unless_forced_and_nothing_is_written(tmp_path, capsys, monkeypatch):
    code, out, text = _mark(tmp_path, capsys, "bob", exists=lambda login: True, monkeypatch=monkeypatch)
    assert code == 1 and "bob still exists on GitHub" in out and "--force" in out and text == MARK_DOC
    code, out, text = _mark(tmp_path, capsys, "bob", "--force", exists=lambda login: True, monkeypatch=monkeypatch)
    assert code == 0 and "`bob` (account deleted)" in text
    code, out, text = _mark(tmp_path, capsys, "bob", exists=lambda login: None, monkeypatch=monkeypatch)       # unknown answer: go on
    assert code == 0


def test_one_refused_login_stops_the_whole_run_before_anything_is_written(tmp_path, capsys, monkeypatch):
    code, out, text = _mark(tmp_path, capsys, "bob", "nobody", monkeypatch=monkeypatch)
    assert code == 1 and "nobody has no entry in the file; nothing marked" in out and text == MARK_DOC


def test_the_marked_document_passes_the_area_table_check():
    text, _ = script.mark_deleted(MARK_DOC, "carol")
    entries = script.parse(text)[0]
    assert script.area_table_problems(text, entries) == []
