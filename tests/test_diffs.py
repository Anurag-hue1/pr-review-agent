from reviewer.diffs import annotate_patch, fingerprint, number_lines, valid_lines

PATCH = """@@ -1,4 +1,5 @@
 import os
-old = 1
+new = 1
+extra = 2
 
 def f():
@@ -20,2 +21,3 @@ def g():
     a = 1
+    b = 2
     return a
\\ No newline at end of file"""


def test_valid_lines_maps_added_and_context_to_new_numbers():
    v = valid_lines(PATCH)
    assert v[1] == "import os"          # context
    assert v[2] == "new = 1"            # added (removed line has no new number)
    assert v[3] == "extra = 2"
    assert v[4] == ""                   # blank context line
    assert v[5] == "def f():"
    assert v[21] == "    a = 1"         # second hunk starts at +21
    assert v[22] == "    b = 2"
    assert v[23] == "    return a"


def test_removed_lines_and_gaps_are_not_valid():
    v = valid_lines(PATCH)
    assert "old = 1" not in v.values()
    assert 6 not in v and 20 not in v    # between hunks


def test_no_newline_marker_is_ignored():
    assert all("No newline" not in t for t in valid_lines(PATCH).values())


def test_empty_context_line_without_leading_space():
    patch = "@@ -1,3 +1,3 @@\n a\n\n+b"      # blank line stripped of its leading space
    assert valid_lines(patch) == {1: "a", 2: "", 3: "b"}


def test_added_line_that_looks_like_a_hunk_header():
    patch = "@@ -0,0 +1,2 @@\n+@@ -1 +1 @@\n+x"
    assert valid_lines(patch) == {1: "@@ -1 +1 @@", 2: "x"}


def test_empty_patch():
    assert valid_lines("") == {}
    assert annotate_patch("") == ""


def test_annotate_patch_numbers_new_side_only():
    out = annotate_patch(PATCH).splitlines()
    assert out[0] == "@@ -1,4 +1,5 @@"
    assert out[1] == "    1   import os"
    assert out[2] == "      - old = 1"
    assert out[3] == "    2 + new = 1"


def test_number_lines():
    assert number_lines("a\nb\n") == "   1 | a\n   2 | b"
    assert number_lines("") == ""


def test_fingerprint_is_stable_when_line_numbers_shift():
    before = {10: "x = 1", 11: "return eval(s)"}
    after = {15: "x = 1", 16: "return eval(s)"}
    assert fingerprint("a.py", 11, before) == fingerprint("a.py", 16, after)


def test_fingerprint_differs_by_path_text_and_repeat():
    lines = {1: "pass", 2: "pass", 3: "other"}
    assert fingerprint("a.py", 1, lines) != fingerprint("a.py", 2, lines)      # same text, 2nd repeat
    assert fingerprint("a.py", 1, lines) != fingerprint("b.py", 1, lines)
    assert fingerprint("a.py", 1, lines) != fingerprint("a.py", 3, lines)
    assert len(fingerprint("a.py", 1, lines)) == 12