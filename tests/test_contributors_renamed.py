"""A renamed GitHub account is not a deleted one (#1417)."""
import json

from contributors_helpers import DOC, pr, script
from test_contributors_mark import MARK_DOC

ENTRY_DOC = MARK_DOC.replace("Text.\n", "Fixed things ([#11](https://github.com/yakew7/Fair-Code/pull/11)) and (#12), closing issue #5.\n", 1)


def test_the_pull_request_numbers_cited_in_an_entry_are_found_in_order_without_repeats():
    assert script.entry_pr_numbers(ENTRY_DOC, "carol") == [11, 12, 5]
    assert script.entry_pr_numbers(ENTRY_DOC, "nobody") == [] and script.entry_pr_numbers(MARK_DOC, "bob") == []
    assert script.entry_pr_numbers(ENTRY_DOC.replace("and (#12)", "and (#11)"), "carol") == [11, 5]          # no repeats


def test_a_cited_pull_request_still_on_github_under_another_login_means_renamed():
    prs = [pr(11, "carol-new", "2026-06-02"), pr(12, "carol-new", "2026-06-03")]
    assert script.renamed_login("carol", ENTRY_DOC, prs) == ("carol-new", 11)


def test_a_deleted_account_has_no_pull_requests_left_or_the_ghost_placeholder():
    assert script.renamed_login("carol", ENTRY_DOC, []) is None                                              # the pages went with the account
    assert script.renamed_login("carol", ENTRY_DOC, [pr(11, "app/", "2026-06-02", bot=True)]) is None        # GitHub's ghost author
    assert script.renamed_login("carol", ENTRY_DOC, [pr(11, "", "2026-06-02")]) is None
    assert script.renamed_login("carol", ENTRY_DOC, [pr(11, "Carol", "2026-06-02")]) is None                  # the same login in another case


GONE = "carol: listed with 1 merged PRs but GitHub shows none"


def test_the_message_says_renamed_and_what_to_edit_instead_of_deleted():
    out = script.explain_gone_accounts([GONE], lambda login: False, lambda login: ("carol-new", 11))
    assert out[0].startswith("carol: the account was renamed to carol-new (pull request #11 of its entry now shows carol-new)")
    assert "not deleted" in out[0] and "change the handle in the entry header, the area rows and the identity map" in out[0]
    deleted = script.explain_gone_accounts([GONE], lambda login: False, lambda login: None)
    assert deleted[0].startswith("carol: no longer exists on GitHub (404)") and "--mark-deleted carol" in deleted[0]
    assert script.explain_gone_accounts([GONE], lambda login: True, lambda login: ("x", 1)) == [GONE]         # an existing account is never renamed


def test_the_check_tells_the_two_apart_with_the_merged_pull_request_data(tmp_path, capsys, monkeypatch):
    prs = [pr(1, "alice", "2026-05-01"), pr(2, "alice", "2026-05-02"), pr(3, "alice", "2026-05-03"), pr(4, "bob", "2026-06-01"),
           pr(5, "bob", "2026-06-05"), pr(6, "carol", "2026-06-02"), pr(7, "carol", "2026-06-09"), pr(11, "ghost-user-new", "2026-06-03")]
    doc = DOC.replace("### Old Timer - `ghost-user` (account deleted)\n\n**1 merged PR · 2 commits · first merged 2026-05-19**\n",
                      "### Old Timer - [@ghost-user](https://github.com/ghost-user)\n\n**1 merged PR · 2 commits · first merged 2026-05-19**\n\n"
                      "Fixed a thing ([#11](https://github.com/yakew7/Fair-Code/pull/11)).\n")
    (tmp_path / "CONTRIBUTORS.md").write_text(doc, encoding="utf-8")
    monkeypatch.setattr(script, "fetch_prs", lambda: prs)
    monkeypatch.setattr(script, "account_exists", lambda login: False)
    assert script.main(["--file", str(tmp_path / "CONTRIBUTORS.md")]) == 1
    out = capsys.readouterr().out
    assert "ghost-user: the account was renamed to ghost-user-new" in out and "not deleted" in out
    monkeypatch.setattr(script, "fetch_prs", lambda: [p for p in prs if p["number"] != 11])
    assert script.main(["--file", str(tmp_path / "CONTRIBUTORS.md")]) == 1
    assert "ghost-user: no longer exists on GitHub (404)" in capsys.readouterr().out


def test_mark_deleted_refuses_a_renamed_account_unless_forced_and_marks_a_really_deleted_one(tmp_path, capsys, monkeypatch):
    (tmp_path / "CONTRIBUTORS.md").write_text(ENTRY_DOC, encoding="utf-8")
    (tmp_path / "prs.json").write_text(json.dumps([pr(11, "carol-new", "2026-06-02")]), encoding="utf-8")
    monkeypatch.setattr(script, "account_exists", lambda login: False)
    base = ["--file", str(tmp_path / "CONTRIBUTORS.md"), "--prs", str(tmp_path / "prs.json"), "--mark-deleted", "carol"]
    assert script.main(base) == 1
    out = capsys.readouterr().out
    assert "carol was renamed to carol-new" in out and "change the handle instead, nothing marked" in out
    assert (tmp_path / "CONTRIBUTORS.md").read_text(encoding="utf-8") == ENTRY_DOC
    assert script.main(base + ["--force"]) == 0 and "`carol` (account deleted)" in (tmp_path / "CONTRIBUTORS.md").read_text(encoding="utf-8")
    (tmp_path / "CONTRIBUTORS.md").write_text(ENTRY_DOC, encoding="utf-8")
    (tmp_path / "prs.json").write_text("[]", encoding="utf-8")                                              # the pages are gone: really deleted
    assert script.main(base) == 0


def test_a_failed_lookup_is_not_a_rename(tmp_path, capsys, monkeypatch):
    (tmp_path / "CONTRIBUTORS.md").write_text(ENTRY_DOC, encoding="utf-8")
    (tmp_path / "prs.json").write_text(json.dumps([pr(11, "carol-new", "2026-06-02")]), encoding="utf-8")
    monkeypatch.setattr(script, "account_exists", lambda login: None)                                        # gh failed: go on as before
    assert script.main(["--file", str(tmp_path / "CONTRIBUTORS.md"), "--prs", str(tmp_path / "prs.json"), "--mark-deleted", "carol"]) == 0
