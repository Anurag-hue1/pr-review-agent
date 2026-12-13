from reviewer.review import format_comment


def test_no_issues():
    out = format_comment({"summary": "Looks good.", "issues": []})
    assert out.startswith("## 🤖 Automated PR review")
    assert "Looks good." in out
    assert "No issues found." in out


def test_single_issue_rendered():
    result = {
        "summary": "One problem.",
        "issues": [{"severity": "high", "file": "app/db.py",
                    "problem": "SQL injection", "suggestion": "Use placeholders"}],
    }
    out = format_comment(result)
    assert "**[HIGH]**" in out
    assert "`app/db.py`" in out
    assert "SQL injection" in out
    assert "Suggestion: Use placeholders" in out
    assert "No issues found." not in out


def test_multiple_issues_keep_order():
    result = {"summary": "", "issues": [
        {"severity": "low", "file": "a.py", "problem": "first", "suggestion": "x"},
        {"severity": "medium", "file": "b.py", "problem": "second", "suggestion": "y"},
    ]}
    out = format_comment(result)
    assert out.index("first") < out.index("second")
    assert "**[LOW]**" in out and "**[MEDIUM]**" in out


def test_missing_fields_do_not_crash():
    out = format_comment({"issues": [{}]})
    assert "**[?]**" in out


def test_empty_result_dict():
    out = format_comment({})
    assert "No issues found." in out


def test_severity_none_does_not_crash():
    out = format_comment({"issues": [{"severity": None, "problem": "p"}]})
    assert "**[NONE]**" in out