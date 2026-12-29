#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Apply a unified diff using only the Python standard library.

This replaces the external ``patch`` and ``git`` binaries, neither of
which is present in the clean ``python:3.12-slim`` image. It supports
the git-style patches shipped in this repository: multiple files,
multiple hunks per file, file creation and deletion via /dev/null,
and the "\\ No newline at end of file" marker. Context and deleted
lines must match the target file exactly; any mismatch aborts before
anything is written.

Usage:
    python3 solution/apply_patch.py [--root DIR] [--reverse]
                                    [--dry-run] PATCH
    python3 solution/apply_patch.py --check-applied PATCH

--check-applied exits 0 only when the patch is already applied
(equivalent to a reverse dry run), which keeps solve.sh idempotent.
"""

import os
import re
import sys

HUNK_RE = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")


class PatchError(Exception):
    pass


def _strip_prefix(path):
    path = path.split("\t", 1)[0].strip()
    if path == "/dev/null":
        return None
    if path.startswith(("a/", "b/")):
        path = path[2:]
    parts = path.split("/")
    if os.path.isabs(path) or ".." in parts or "" in parts:
        raise PatchError("unsafe path in patch: %r" % path)
    return path


def _parse(text):
    """Parse unified diff text into a list of per-file dicts."""
    lines = text.splitlines(keepends=True)
    files = []
    i = 0
    while i < len(lines):
        line = lines[i]
        if not line.startswith("--- "):
            i += 1
            continue
        if i + 1 >= len(lines) or not lines[i + 1].startswith("+++ "):
            raise PatchError("malformed file header near line %d" % (i + 1))
        entry = {
            "old_path": _strip_prefix(line[4:]),
            "new_path": _strip_prefix(lines[i + 1][4:]),
            "hunks": [],
        }
        i += 2
        while i < len(lines):
            match = HUNK_RE.match(lines[i])
            if not match:
                break
            old_start = int(match.group(1))
            old_count = int(match.group(2)) if match.group(2) else 1
            new_start = int(match.group(3))
            new_count = int(match.group(4)) if match.group(4) else 1
            hunk = {
                "old_start": old_start, "old_count": old_count,
                "new_start": new_start, "new_count": new_count,
                "old_lines": [], "new_lines": [],
            }
            i += 1
            old_left, new_left = old_count, new_count
            last_sides = ()
            while i < len(lines) and (old_left > 0 or new_left > 0):
                raw = lines[i]
                i += 1
                if raw.startswith("\\"):
                    # "\ No newline at end of file": strip the newline
                    # from the line it follows, on the side(s) it touched.
                    for key in last_sides:
                        if hunk[key] and hunk[key][-1].endswith("\n"):
                            hunk[key][-1] = hunk[key][-1][:-1]
                    continue
                tag = raw[:1]
                body = raw[1:] if tag in (" ", "-", "+") else raw
                if tag == "-":
                    hunk["old_lines"].append(body)
                    old_left -= 1
                    last_sides = ("old_lines",)
                elif tag == "+":
                    hunk["new_lines"].append(body)
                    new_left -= 1
                    last_sides = ("new_lines",)
                elif tag == " " or raw in ("\n", ""):
                    if raw in ("\n", ""):
                        body = "\n"
                    hunk["old_lines"].append(body)
                    hunk["new_lines"].append(body)
                    old_left -= 1
                    new_left -= 1
                    last_sides = ("old_lines", "new_lines")
                else:
                    raise PatchError("unexpected hunk line: %r" % raw)
            # A trailing no-newline marker may follow the final line.
            if i < len(lines) and lines[i].startswith("\\"):
                for key in last_sides:
                    if hunk[key] and hunk[key][-1].endswith("\n"):
                        hunk[key][-1] = hunk[key][-1][:-1]
                i += 1
            if old_left != 0 or new_left != 0:
                raise PatchError("hunk line counts do not add up")
            entry["hunks"].append(hunk)
        if not entry["hunks"]:
            raise PatchError("no hunks for %r" % (entry["new_path"],))
        files.append(entry)
    if not files:
        raise PatchError("no file patches found")
    return files


def _apply_hunks(original, hunks, reverse):
    result = list(original)
    offset = 0
    for hunk in hunks:
        if reverse:
            start, count = hunk["new_start"], hunk["new_count"]
            expect, replacement = hunk["new_lines"], hunk["old_lines"]
        else:
            start, count = hunk["old_start"], hunk["old_count"]
            expect, replacement = hunk["old_lines"], hunk["new_lines"]
        index = (start - 1 if count else start) + offset
        if index < 0 or result[index:index + len(expect)] != expect:
            raise PatchError(
                "context mismatch at line %d" % start)
        result[index:index + len(expect)] = replacement
        offset += len(replacement) - len(expect)
    return result


def apply_patch(patch_path, root=".", reverse=False, dry_run=False):
    """Apply the patch at patch_path under root. Returns changed paths."""
    with open(patch_path, encoding="utf-8", newline="") as handle:
        entries = _parse(handle.read())
    planned = []  # (absolute path, new text or None to delete)
    for entry in entries:
        src = entry["new_path"] if reverse else entry["old_path"]
        dst = entry["old_path"] if reverse else entry["new_path"]
        if src is None:
            original = []
        else:
            src_abs = os.path.join(root, src)
            if not os.path.isfile(src_abs):
                raise PatchError("target file missing: %s" % src)
            with open(src_abs, encoding="utf-8", newline="") as handle:
                original = handle.read().splitlines(keepends=True)
        updated = _apply_hunks(original, entry["hunks"], reverse)
        if dst is None:
            planned.append((os.path.join(root, src), None))
        else:
            planned.append((os.path.join(root, dst), "".join(updated)))
    if not dry_run:
        for path, text in planned:
            if text is None:
                os.remove(path)
            else:
                parent = os.path.dirname(path)
                if parent:
                    os.makedirs(parent, exist_ok=True)
                with open(path, "w", encoding="utf-8", newline="") as handle:
                    handle.write(text)
    return [path for path, _ in planned]


def main(argv):
    root = "."
    reverse = False
    dry_run = False
    patch_path = None
    args = list(argv[1:])
    while args:
        arg = args.pop(0)
        if arg == "--root":
            root = args.pop(0)
        elif arg == "--reverse":
            reverse = True
        elif arg == "--dry-run":
            dry_run = True
        elif arg == "--check-applied":
            reverse = True
            dry_run = True
        elif arg.startswith("-"):
            print("unknown option: %s" % arg, file=sys.stderr)
            return 2
        else:
            patch_path = arg
    if patch_path is None:
        print(__doc__, file=sys.stderr)
        return 2
    try:
        apply_patch(patch_path, root=root, reverse=reverse,
                    dry_run=dry_run)
    except (PatchError, OSError) as exc:
        print("apply_patch: %s" % exc, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
