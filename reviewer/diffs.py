"""Pure helpers for GitHub unified-diff patches (no network)."""
import hashlib
import re

HUNK = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,\d+)? @@")


def _walk(patch):
    """Yield (new_line_number, kind, text). kind: '@' hunk header, '+' added, ' ' context, '-' removed."""
    new = None
    for raw in patch.splitlines():
        m = HUNK.match(raw)
        if m:
            new = int(m.group(1))
            yield None, "@", raw
            continue
        if new is None or raw.startswith("\\"):   # before first hunk, or "\ No newline at end of file"
            continue
        kind, text = raw[:1], raw[1:]
        if kind == "-":
            yield None, "-", text
        elif kind == "+":
            yield new, "+", text
            new += 1
        else:                                       # context line (may be an empty string)
            yield new, " ", text
            new += 1


def valid_lines(patch):
    """{new-file line number: text} for lines GitHub lets us comment on (added + context)."""
    return {n: t for n, k, t in _walk(patch) if k in ("+", " ")}


def annotate_patch(patch):
    """Diff with new-file line numbers in front, so the model can cite real line numbers."""
    out = []
    for n, kind, text in _walk(patch):
        if kind == "@":
            out.append(text)
        elif kind == "-":
            out.append(f"{'':>5} - {text}")
        else:
            out.append(f"{n:>5} {kind} {text}")
    return "\n".join(out)


def number_lines(content):
    return "\n".join(f"{i:>4} | {line}" for i, line in enumerate(content.splitlines(), 1))


def fingerprint(path, line, lines):
    """Stable id for a finding: file + text of the flagged line + which repeat of that text.

    Survives line-number shifts between pushes, so the same finding is not posted twice.
    """
    text = lines[line].strip()
    nth = sum(1 for n, t in lines.items() if n < line and t.strip() == text)
    return hashlib.sha256(f"{path}\n{text}\n{nth}".encode()).hexdigest()[:12]