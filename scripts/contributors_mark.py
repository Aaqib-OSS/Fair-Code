"""Marking a contributor whose GitHub account no longer exists (#1381).

A deleted account needs the same edits every time: the entry's header link becomes `login` (account deleted) and so does the link in
each Contributions by area row, as TanishGoyal-Dev's, nivedmahendran's and bfs2021's are. `check_contributors.py` says when that is
needed (#1367); `--mark-deleted LOGIN [LOGIN ...]` makes the edits.
"""
from __future__ import annotations

import difflib
import re
from pathlib import Path

if __package__:
    from .contributors_entries import parse, renamed_login
else:
    from contributors_entries import parse, renamed_login


def save(args, before: str, after: str) -> bool:
    """Write `after` to `args.file`, or with `--dry-run` print the unified diff from `before` and write nothing (#1407). True when written."""
    if getattr(args, "dry_run", False):
        name = args.file.name
        print("".join(difflib.unified_diff(before.splitlines(True), after.splitlines(True), f"a/{name}", f"b/{name}")), end="")
        print("dry run: nothing was written")
        return False
    args.file.write_text(after, encoding="utf-8")
    return True


def mark_deleted(text: str, login: str) -> tuple[str, int]:
    """(new text, number of area rows changed) with `login`'s entry header and its Contributions by area links marked
    `login` (account deleted). Raises ValueError for a login with no entry or one that is already marked."""
    entry = next((e for e in parse(text)[0] if e["handle"].lower() == login.lower()), None)
    if entry is None:
        raise ValueError(f"{login} has no entry in the file")
    if entry["deleted"]:
        raise ValueError(f"{login} is already marked as a deleted account")
    handle = entry["handle"]
    link = re.compile(r"\[@" + re.escape(handle) + r"\]\(https://github\.com/" + re.escape(handle) + r"\)", re.IGNORECASE)
    replacement = f"`{handle}` (account deleted)"
    header = re.compile(r"^(### .*?)" + link.pattern + r"(.*)$", re.MULTILINE | re.IGNORECASE)
    text, headers = header.subn(lambda m: m.group(1) + replacement + m.group(2), text, count=1)
    if headers != 1:
        raise ValueError(f"could not find the header of {handle}'s entry")
    start = text.find("## Contributions by area")
    rows = 0
    if start != -1:
        end = text.find("\n## ", start + 5)
        end = len(text) if end == -1 else end
        section, rows = link.subn(replacement, text[start:end])
        text = text[:start] + section + text[end:]
    return text, rows


def unlink_pull_requests(text: str, login: str) -> tuple[str, list[int]]:
    """Rewrite `[#N](https://github.com/.../pull/N)` to plain `#N` inside the entry of the already marked `login` and add one sentence saying why
    (#1395): a deleted account takes its pull request pages with it, so they 404. Returns (text, the PR numbers unlinked), unchanged when the entry
    has no such links."""
    header = re.search(r"^### [^\n]*`" + re.escape(login) + r"` \(account deleted\)[^\n]*$", text, re.MULTILINE | re.IGNORECASE)
    if header is None:
        return text, []
    nxt = re.search(r"\n(?:### |## |---\n)", text[header.end():])
    end = header.end() + (nxt.start() if nxt else len(text) - header.end())
    body = text[header.end():end]
    numbers: list[int] = []

    def plain(match):
        numbers.append(int(match.group(1)))
        return f"#{match.group(1)}"

    body = re.sub(r"\[#(\d+)\]\(https://github\.com/[^/)]+/[^/)]+/pull/\1\)", plain, body)
    if not numbers:
        return text, []
    body = body.rstrip("\n") + (f" The pull request page{'s' if len(numbers) > 1 else ''} {', '.join(f'#{n}' for n in numbers)} "
                                f"{'were' if len(numbers) > 1 else 'was'} removed from GitHub together with the account, so "
                                f"{'they are' if len(numbers) > 1 else 'it is'} not linked.") + "\n"
    return text[:header.end()] + body + text[end:], numbers


def markdown_files(root) -> list[Path]:
    """Every markdown file under `root`: the tracked ones from `git ls-files` (the files the weekly link check reads), or, outside a git
    checkout, every `*.md` except under dot folders and node_modules (#1418)."""
    import subprocess
    root = Path(root)
    try:
        done = subprocess.run(["git", "-C", str(root), "ls-files", "*.md"], capture_output=True, text=True, timeout=30)
        if done.returncode == 0 and done.stdout.strip():
            return sorted(root / name for name in done.stdout.splitlines() if (root / name).is_file())
    except (OSError, subprocess.SubprocessError):
        pass
    return sorted(path for path in root.rglob("*.md")
                  if not any(part.startswith(".") or part == "node_modules" for part in path.relative_to(root).parts))


def remaining_links(root, login: str, numbers: list[int], names=None, skip=("CONTRIBUTORS.md",)) -> list[str]:
    """`file:line` of every line of the other markdown files that still links the deleted `login` or one of `numbers` as a pull request, so the
    next weekly link check does not find them first (#1395). All markdown files are read, as the weekly link check does (#1418), except those
    named in `skip` (CONTRIBUTORS.md, which was just rewritten); `names` limits the search to those files. Only reported, never edited."""
    found = []
    pattern = re.compile(r"github\.com/" + re.escape(login) + r"(?![\w-])|/pull/(?:" + "|".join(str(n) for n in numbers or [0]) + r")(?!\d)", re.IGNORECASE)
    root = Path(root)
    paths = [root / name for name in names] if names is not None else markdown_files(root)
    for path in paths:
        if path.is_file() and path.name not in skip:
            shown = path.relative_to(root).as_posix()
            found += [f"{shown}:{number}" for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1) if pattern.search(line)]
    return found


def run_mark_deleted(args, text: str, exists, prs: list[dict] | None = None) -> int:
    """`--mark-deleted LOGIN ...`: validate every login first (an unknown or already marked one, or an account that still answers
    unless `--force`) so nothing is written when one is refused, then write the file once. `exists(login)` is
    contributors_github.account_exists."""
    logins = list(dict.fromkeys(args.mark_deleted))
    original = text
    for login in logins:
        if exists(login) is True and not args.force:
            print(f"error: {login} still exists on GitHub (gh api users/{login} answers); nothing marked (--force to mark it anyway)")
            return 1
        renamed = renamed_login(login, text, prs or []) if exists(login) is False else None
        if renamed and not args.force:          # a renamed account answers 404 for its old login too (#1417)
            print(f"error: {login} was renamed to {renamed[0]} (pull request #{renamed[1]} of its entry now shows that login), not deleted; "
                  "change the handle instead, nothing marked (--force to mark it anyway)")
            return 1
    done, unlinked = [], {}
    try:
        for login in logins:
            text, rows = mark_deleted(text, login)
            text, unlinked[login] = unlink_pull_requests(text, login)
            extra = f", {len(unlinked[login])} pull request link{'s' if len(unlinked[login]) != 1 else ''} unlinked" if unlinked[login] else ""
            done.append(f"{login} (header and {rows} area row{'s' if rows != 1 else ''}{extra})")
    except ValueError as error:
        print(f"error: {error}; nothing marked")
        return 1
    written = save(args, original, text)
    print(("marked as deleted accounts: " if written else "would mark as deleted accounts: ") + ", ".join(done))
    for login in logins:
        left = remaining_links(args.file.parent, login, unlinked[login])
        if left:
            print(f"still linking {login} or its pull requests (edit by hand): " + ", ".join(left))
    return 0
