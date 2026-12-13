"""Marking a contributor whose GitHub account no longer exists (#1381).

A deleted account needs the same edits every time: the entry's header link becomes `login` (account deleted) and so does the link in
each Contributions by area row, as TanishGoyal-Dev's, nivedmahendran's and bfs2021's are. `check_contributors.py` says when that is
needed (#1367); `--mark-deleted LOGIN [LOGIN ...]` makes the edits.
"""
from __future__ import annotations

import re

if __package__:
    from .contributors_entries import parse
else:
    from contributors_entries import parse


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


def run_mark_deleted(args, text: str, exists) -> int:
    """`--mark-deleted LOGIN ...`: validate every login first (an unknown or already marked one, or an account that still answers
    unless `--force`) so nothing is written when one is refused, then write the file once. `exists(login)` is
    contributors_github.account_exists."""
    logins = list(dict.fromkeys(args.mark_deleted))
    for login in logins:
        if exists(login) is True and not args.force:
            print(f"error: {login} still exists on GitHub (gh api users/{login} answers); nothing marked (--force to mark it anyway)")
            return 1
    done = []
    try:
        for login in logins:
            text, rows = mark_deleted(text, login)
            done.append(f"{login} (header and {rows} area row{'s' if rows != 1 else ''})")
    except ValueError as error:
        print(f"error: {error}; nothing marked")
        return 1
    args.file.write_text(text, encoding="utf-8")
    print("marked as deleted accounts: " + ", ".join(done))
    return 0
