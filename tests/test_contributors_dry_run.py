"""`--dry-run` for `--stub` and `--mark-deleted` (#1407): the diff instead of a write."""
import json

import pytest

from contributors_helpers import PRS, STUB_DOC, pr, script
from test_contributors_mark import MARK_DOC  # noqa: F401 - the same document the mark tests use


@pytest.fixture(autouse=True)
def no_real_pull_request_fetch(monkeypatch):
    """--mark-deleted reads the merged pull requests to tell a renamed account from a deleted one (#1417); these tests must not ask GitHub."""
    monkeypatch.setattr(script, "fetch_prs", lambda: [])


def _stub_files(tmp_path):
    prs = PRS + [dict(pr(110, "dave", "2026-10-30"), title="fix: a")]
    (tmp_path / "CONTRIBUTORS.md").write_text(STUB_DOC, encoding="utf-8")
    (tmp_path / "prs.json").write_text(json.dumps(prs), encoding="utf-8")
    return ["--file", str(tmp_path / "CONTRIBUTORS.md"), "--prs", str(tmp_path / "prs.json")]


def test_stub_dry_run_prints_the_diff_and_leaves_the_file_byte_for_byte(tmp_path, capsys):
    # #1407: after a wrong login or area the only way back was git checkout
    base = _stub_files(tmp_path)
    assert script.main(base + ["--stub", "dave", "--dry-run"]) == 0
    out = capsys.readouterr().out
    assert "--- a/CONTRIBUTORS.md" in out and "+++ b/CONTRIBUTORS.md" in out and "+### [@dave](https://github.com/dave)" in out
    assert "dry run: nothing was written" in out and "would add a stub entry for dave" in out and "added a stub" not in out
    assert (tmp_path / "CONTRIBUTORS.md").read_text(encoding="utf-8") == STUB_DOC
    assert script.main(base + ["--stub", "dave"]) == 0                                 # the same command without the flag writes
    assert "[@dave](https://github.com/dave)" in (tmp_path / "CONTRIBUTORS.md").read_text(encoding="utf-8")


def test_a_refused_stub_still_exits_1_in_a_dry_run(tmp_path, capsys):
    base = _stub_files(tmp_path)
    assert script.main(base + ["--stub", "bob", "--dry-run"]) == 1
    assert "already has an entry" in capsys.readouterr().out
    assert (tmp_path / "CONTRIBUTORS.md").read_text(encoding="utf-8") == STUB_DOC


def test_mark_deleted_dry_run_prints_the_header_and_area_row_changes_without_writing(tmp_path, capsys, monkeypatch):
    (tmp_path / "CONTRIBUTORS.md").write_text(MARK_DOC, encoding="utf-8")
    monkeypatch.setattr(script, "account_exists", lambda login: False)
    assert script.main(["--file", str(tmp_path / "CONTRIBUTORS.md"), "--mark-deleted", "carol", "--dry-run"]) == 0
    out = capsys.readouterr().out
    assert "-### [@carol](https://github.com/carol)" in out and "+### `carol` (account deleted)" in out
    assert out.count("`carol` (account deleted)") >= 3                                # the header and two area rows, as + lines (and context)
    assert "would mark as deleted accounts: carol (header and 2 area rows)" in out and "dry run: nothing was written" in out
    assert (tmp_path / "CONTRIBUTORS.md").read_text(encoding="utf-8") == MARK_DOC


def test_a_refused_mark_deleted_exits_1_in_a_dry_run_too(tmp_path, capsys, monkeypatch):
    (tmp_path / "CONTRIBUTORS.md").write_text(MARK_DOC, encoding="utf-8")
    monkeypatch.setattr(script, "account_exists", lambda login: True)
    assert script.main(["--file", str(tmp_path / "CONTRIBUTORS.md"), "--mark-deleted", "carol", "--dry-run"]) == 1
    assert "still exists on GitHub" in capsys.readouterr().out


def test_dry_run_needs_stub_or_mark_deleted(tmp_path, capsys):
    (tmp_path / "CONTRIBUTORS.md").write_text(STUB_DOC, encoding="utf-8")
    with pytest.raises(SystemExit) as stopped:
        script.main(["--file", str(tmp_path / "CONTRIBUTORS.md"), "--pending", "--dry-run"])
    assert stopped.value.code == 2 and "--dry-run only goes with --stub or --mark-deleted" in capsys.readouterr().err


def test_a_stub_dry_run_does_not_write_the_save_commits_file_but_a_real_run_does(tmp_path, capsys, monkeypatch):
    # #1425: --dry-run promised to change nothing, but --save-commits still wrote its file
    base = _stub_files(tmp_path)
    data = {"live": {"alice": 6, "Bob": 5, "carol": 3, "dave": 1}, "after_snapshot": {}}
    monkeypatch.setattr(script, "fetch_commit_data", lambda entries, since: dict(data))
    monkeypatch.setattr(script, "snapshot_time", lambda prs, through: "2026-10-24T00:00:00Z")
    script._COMMIT_DATA.clear()
    saved = tmp_path / "commits.json"
    assert script.main(base + ["--stub", "dave", "--commits", "--save-commits", str(saved), "--dry-run"]) == 0
    out = capsys.readouterr().out
    assert not saved.exists() and f"dry run: {saved} was not written" in out
    assert "+### [@dave](https://github.com/dave)" in out and "**1 merged PR · 1 commit" in out      # the counts still feed the diff
    assert (tmp_path / "CONTRIBUTORS.md").read_text(encoding="utf-8") == STUB_DOC
    script._COMMIT_DATA.clear()
    assert script.main(base + ["--stub", "dave", "--commits", "--save-commits", str(saved)]) == 0
    assert json.loads(saved.read_text(encoding="utf-8"))["live"]["dave"] == 1
    script._COMMIT_DATA.clear()
