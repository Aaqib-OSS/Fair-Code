"""`check_contributors.py --mark-deleted` (#1381): the edits a deleted GitHub account needs."""
import pytest

from contributors_helpers import script


@pytest.fixture(autouse=True)
def no_real_pull_request_fetch(monkeypatch):
    """--mark-deleted reads the merged pull requests to tell a renamed account from a deleted one (#1417); these tests must not ask GitHub."""
    monkeypatch.setattr(script, "fetch_prs", lambda: [])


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


PR_DOC = MARK_DOC.replace("Built things with [@bob](https://github.com/bob)'s own words kept.",
                          "Two fixes ([#11](https://github.com/yakew7/Fair-Code/pull/11)) and ([#12](https://github.com/yakew7/Fair-Code/pull/12)).")


def test_the_marked_entrys_pull_request_links_become_plain_numbers_with_one_sentence():
    # #1395: a deleted account takes its pull request pages with it, so the weekly link check found them next
    marked, _ = script.mark_deleted(PR_DOC, "bob")
    text, numbers = script.unlink_pull_requests(marked, "bob")
    assert numbers == [11, 12]
    assert "Two fixes (#11) and (#12). The pull request pages #11, #12 were removed from GitHub together with the account, so they are not linked." in text
    assert text.count("pull/11") == 0 and "[@carol]" in text                                  # the next entry is untouched


def test_one_link_gets_the_singular_sentence_and_an_entry_without_links_is_unchanged():
    one = PR_DOC.replace(" and ([#12](https://github.com/yakew7/Fair-Code/pull/12))", "")
    marked, _ = script.mark_deleted(one, "bob")
    text, numbers = script.unlink_pull_requests(marked, "bob")
    assert numbers == [11] and "The pull request page #11 was removed from GitHub together with the account, so it is not linked." in text
    marked, _ = script.mark_deleted(MARK_DOC, "bob")
    assert script.unlink_pull_requests(marked, "bob") == (marked, [])
    assert script.unlink_pull_requests(MARK_DOC, "bob") == (MARK_DOC, [])                      # not marked yet: no header to find
    other = script.mark_deleted(PR_DOC.replace("[@carol](https://github.com/carol)\n", "[@carol](https://github.com/carol)\n"), "carol")[0]
    assert script.unlink_pull_requests(other, "carol")[1] == []                                # carol has no links: bob's are not touched


def test_the_command_unlinks_and_lists_the_lines_of_the_other_records_that_still_link(tmp_path, capsys, monkeypatch):
    (tmp_path / "CONTRIBUTORS.md").write_text(PR_DOC, encoding="utf-8")
    (tmp_path / "CHANGELOG.md").write_text("ok line\nby [@bob](https://github.com/bob) in [#11](https://github.com/yakew7/Fair-Code/pull/11)\nunrelated\n", encoding="utf-8")
    (tmp_path / "METRICS.md").write_text("a note with https://github.com/bobby-other and pull/110 only\n", encoding="utf-8")
    monkeypatch.setattr(script, "account_exists", lambda login: False)
    assert script.main(["--file", str(tmp_path / "CONTRIBUTORS.md"), "--mark-deleted", "bob"]) == 0
    out = capsys.readouterr().out
    assert "bob (header and 1 area row, 2 pull request links unlinked)" in out
    assert "still linking bob or its pull requests (edit by hand): CHANGELOG.md:2" in out and "METRICS.md" not in out     # bobby-other and pull/110 differ
    assert (tmp_path / "CHANGELOG.md").read_text(encoding="utf-8").count("github.com/bob") == 1                         # reported, never edited
    assert "pull/11)" not in (tmp_path / "CONTRIBUTORS.md").read_text(encoding="utf-8")


def test_remaining_links_matches_whole_names_and_numbers_only(tmp_path):
    (tmp_path / "README.md").write_text("https://github.com/bob\nhttps://github.com/bobby\nhttps://github.com/bob-x\n/pull/11\n/pull/111\n", encoding="utf-8")
    assert script.remaining_links(tmp_path, "bob", [11], names=("README.md", "missing.md")) == ["README.md:1", "README.md:4"]
    assert script.remaining_links(tmp_path, "nobody", []) == []


def test_a_link_in_an_explainer_or_any_markdown_file_is_found_and_contributors_itself_is_skipped(tmp_path):
    # #1418: the weekly link check reads every markdown file, and only four record files were scanned
    (tmp_path / "explainers").mkdir()
    (tmp_path / "explainers" / "topic.md").write_text("intro\nsee https://github.com/bob for more\n", encoding="utf-8")
    (tmp_path / "SECURITY.md").write_text("fine\n[#11](https://github.com/o/r/pull/11)\n", encoding="utf-8")
    (tmp_path / "CONTRIBUTORS.md").write_text("### [@bob](https://github.com/bob)\n", encoding="utf-8")
    (tmp_path / ".hidden").mkdir()
    (tmp_path / ".hidden" / "notes.md").write_text("https://github.com/bob\n", encoding="utf-8")
    (tmp_path / "node_modules").mkdir()
    (tmp_path / "node_modules" / "pkg.md").write_text("https://github.com/bob\n", encoding="utf-8")
    assert script.remaining_links(tmp_path, "bob", [11]) == ["SECURITY.md:2", "explainers/topic.md:2"]
    assert script.remaining_links(tmp_path, "bob", [11], names=("SECURITY.md",)) == ["SECURITY.md:2"]          # names still limits the search
    assert script.remaining_links(tmp_path, "nobody", []) == []


def test_in_a_git_checkout_the_tracked_markdown_files_are_the_ones_read(tmp_path):
    import subprocess
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    (tmp_path / "tracked.md").write_text("https://github.com/bob\n", encoding="utf-8")
    (tmp_path / "untracked.md").write_text("https://github.com/bob\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(tmp_path), "add", "tracked.md"], check=True)
    assert [p.name for p in script.markdown_files(tmp_path)] == ["tracked.md"]
    assert script.remaining_links(tmp_path, "bob", []) == ["tracked.md:1"]


def test_the_command_reports_a_leftover_link_in_an_explainer(tmp_path, capsys, monkeypatch):
    (tmp_path / "CONTRIBUTORS.md").write_text(MARK_DOC, encoding="utf-8")
    (tmp_path / "explainers").mkdir()
    (tmp_path / "explainers" / "x.md").write_text("cited [@carol](https://github.com/carol)\n", encoding="utf-8")
    monkeypatch.setattr(script, "account_exists", lambda login: False)
    assert script.main(["--file", str(tmp_path / "CONTRIBUTORS.md"), "--mark-deleted", "carol"]) == 0
    assert "still linking carol or its pull requests (edit by hand): explainers/x.md:1" in capsys.readouterr().out
