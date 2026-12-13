from evaluation.cases import CASES, make_diff


def test_header_lines():
    d = make_diff("app/x.py", "a = 1\n")
    assert d.startswith("diff --git a/app/x.py b/app/x.py\n")
    assert "new file mode 100644" in d
    assert "--- /dev/null" in d
    assert "+++ b/app/x.py" in d


def test_hunk_header_counts_lines():
    d = make_diff("x.py", "a = 1\nb = 2\nc = 3\n")
    assert "@@ -0,0 +1,3 @@" in d


def test_every_body_line_is_prefixed_with_plus():
    d = make_diff("x.py", "a = 1\nb = 2")
    body = d.split("@@ -0,0 +1,2 @@\n", 1)[1].splitlines()
    assert body == ["+a = 1", "+b = 2"]


def test_leading_and_trailing_blank_lines_are_stripped():
    d = make_diff("x.py", "\n\nprint('hi')\n\n")
    assert "@@ -0,0 +1,1 @@" in d
    assert d.endswith("+print('hi')\n")


def test_blank_line_inside_code_is_kept():
    d = make_diff("x.py", "a = 1\n\nb = 2\n")
    assert "@@ -0,0 +1,3 @@" in d
    assert "\n+\n" in d


def test_all_eval_cases_build_valid_diffs():
    for c in CASES:
        d = make_diff(c["file"], c["code"])
        assert f"+++ b/{c['file']}" in d, c["id"]
        assert d.endswith("\n"), c["id"]


def test_eval_case_shape():
    ids = [c["id"] for c in CASES]
    assert len(ids) == len(set(ids)), "duplicate case ids"
    assert len(CASES) == 18
    assert sum(c["bug"] for c in CASES) == 12
    for c in CASES:
        if c["bug"]:
            assert c["keywords"], f"{c['id']} is buggy but has no keywords"