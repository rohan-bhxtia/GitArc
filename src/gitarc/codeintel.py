"""C3: read the code itself (no LLM, any language).

Gives the agent the code around the target lines, with line numbers,
so it can explain what they do and cite file:line.
"""

from __future__ import annotations

import re

from gitarc import gitops

# A line that defines a name: "def f", "class C", "function f", "func f", "fn f", or "X = ...".
DEFINES = re.compile(r"^\s*(?:export\s+)?(?:(?:async\s+)?(?:def|class|function|func|fn)\s+(\w+)|(?:const\s+|let\s+|var\s+)?(\w+)\s*=[^=])")
# A line that imports something: import / from / #include / require / use.
IMPORTS = re.compile(r"^\s*(import |from \S+ import |#include|use |.*require\()")
SAFE_NAME = re.compile(r"^[A-Za-z_]\w{2,80}$")
MAX_LINES = 150


# " 42 | code" for lines a..b, like an editor.
def numbered(lines: list[str], a: int, b: int) -> str:
    return "\n".join(f"{n:>5} | {lines[n - 1]}" for n in range(a, b + 1))


def indent(line: str) -> int:
    return len(line) - len(line.lstrip())


# The function/class around lines start..end, found by indentation:
# go UP to the first line indented less (the header),
# go DOWN until a line is back at the header's level (a closing "}" is kept).
def enclosing_block(lines: list[str], start: int, end: int) -> tuple[int, int]:
    level = min((indent(l) for l in lines[start - 1:end] if l.strip()), default=0)
    head = next((n for n in range(start - 1, 0, -1)
                 if lines[n - 1].strip() and indent(lines[n - 1]) < level), None)
    if head is None:                      # top-level code: the lines are their own block
        return start, end
    tail = end
    for n in range(end + 1, len(lines) + 1):
        line = lines[n - 1]
        if line.strip() and indent(line) <= indent(lines[head - 1]):
            if line.strip().startswith("}"):
                tail = n
            break
        tail = n
    return head, min(tail, head + MAX_LINES - 1)


# Where else the repo uses `name` (git grep, whole word). Skips lines skip_from..skip_to of `file`.
def find_usages(repo, name: str, file: str = "", skip_from: int = 0, skip_to: int = 0) -> list[dict]:
    if not SAFE_NAME.match(name):
        raise gitops.GitOpsError(f"Invalid name: {name!r}")
    out = gitops._run_raw(gitops.resolve_repo(repo), ["grep", "-n", "-I", "-w", "-F", "-e", name, "--"], check=False)
    usages = []
    for row in out.stdout.splitlines():
        parts = row.split(":", 2)
        if len(parts) < 3:  # not a "file:line:text" row, e.g. "Binary file x.png matches"
            continue
        path, num, text = parts
        if not (path == file and skip_from <= int(num) <= skip_to):
            usages.append({"file": path, "line": int(num), "text": text.strip()})
    return usages[:12]


# Everything the code analysis needs about lines start..end of `file`. Used by the graph (C4).
def code_context(repo, file: str, start: int, end: int) -> dict:
    root = gitops.resolve_repo(repo)
    rel = gitops.resolve_file(root, file)
    lines = (root / rel).read_text(errors="replace").splitlines()
    b_start, b_end = enclosing_block(lines, start, end)
    names = []
    for line in [*lines[start - 1:end], lines[b_start - 1]]:
        m = DEFINES.match(line)
        name = m and (m.group(1) or m.group(2))
        if name and SAFE_NAME.match(name) and name not in names:
            names.append(name)
    return {
        "file": rel,
        "target": numbered(lines, start, end),
        "block": {"start": b_start, "end": b_end, "text": numbered(lines, b_start, b_end)},
        "imports": [f"{n}: {l.strip()}" for n, l in enumerate(lines, 1) if IMPORTS.match(l)][:30],
        "usages": {name: find_usages(root, name, rel, b_start, b_end) for name in names[:5]},
    }


# Lines a..b of any file in the repo, numbered. The agent's read_code tool (C4).
def read_code(repo, file: str, start: int, end: int) -> dict:
    root = gitops.resolve_repo(repo)
    rel = gitops.resolve_file(root, file)
    lines = (root / rel).read_text(errors="replace").splitlines()
    end = min(end, len(lines), start + MAX_LINES - 1)
    return {"file": rel, "start": start, "end": end, "text": numbered(lines, start, end)}
