import json
import os
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from evaluation import baseline
from evaluation.cases import CASES


def fake_proc(stdout="", returncode=0, stderr=""):
    return SimpleNamespace(stdout=stdout, returncode=returncode, stderr=stderr)


# ---------- tool wrappers (subprocess mocked) ----------
def test_run_bandit_returns_rule_ids():
    out = json.dumps({"results": [{"test_id": "B608"}, {"test_id": "B105"}]})
    with patch("evaluation.baseline.subprocess.run", return_value=fake_proc(out, 1)):
        assert baseline.run_bandit("x.py") == ["B608", "B105"]


def test_run_bandit_no_findings():
    with patch("evaluation.baseline.subprocess.run",
               return_value=fake_proc(json.dumps({"results": []}), 0)):
        assert baseline.run_bandit("x.py") == []


def test_run_ruff_returns_codes_and_passes_select():
    out = json.dumps([{"code": "E722"}, {"code": "F821"}])
    with patch("evaluation.baseline.subprocess.run", return_value=fake_proc(out, 1)) as run:
        assert baseline.run_ruff("x.py", "E,F") == ["E722", "F821"]
    cmd = run.call_args.args[0]
    assert cmd[cmd.index("--select") + 1] == "E,F"
    assert "--isolated" in cmd


def test_run_ruff_empty_output():
    with patch("evaluation.baseline.subprocess.run", return_value=fake_proc("[]", 0)):
        assert baseline.run_ruff("x.py", "E,F") == []


def test_tool_crash_raises():
    with patch("evaluation.baseline.subprocess.run",
               return_value=fake_proc("", 2, "boom")):
        with pytest.raises(RuntimeError, match="failed"):
            baseline.run_ruff("x.py", "E,F")


def test_tool_cannot_start_raises_runtime_error():
    with patch("evaluation.baseline.subprocess.run", side_effect=OSError("blocked")):
        with pytest.raises(RuntimeError, match="could not start"):
            baseline.run_bandit("x.py")


# ---------- scoring ----------
def test_summarize_counts_bugs_and_false_alarms():
    flagged = {c["id"]: False for c in CASES}
    flagged["sql_injection"] = True      # bug caught
    flagged["off_by_one"] = True         # bug caught
    flagged["clean_add"] = True          # false alarm
    assert baseline.summarize(flagged) == (2, 12, 1, 6)


def test_summarize_ignores_errors():
    flagged = {c["id"]: None for c in CASES}
    assert baseline.summarize(flagged) == (0, 12, 0, 6)


def test_union_is_or():
    assert baseline.union({"a": True, "b": False}, {"a": False, "b": False, "c": True}) == \
        {"a": True, "b": False, "c": True}


def test_load_llm_missing_file(tmp_path):
    assert baseline.load_llm(str(tmp_path / "nope.json")) == {}


def test_load_llm_maps_results_and_errors(tmp_path):
    p = tmp_path / "r.json"
    p.write_text(json.dumps([
        {"id": "a", "bug": True, "result": True},
        {"id": "b", "bug": False, "result": False},
        {"id": "c", "bug": True, "error": True},
    ]))
    assert baseline.load_llm(str(p)) == {"a": True, "b": False, "c": None}


def test_cell_wording():
    bug = {"bug": True}
    clean = {"bug": False}
    assert baseline.cell(bug, True, ["B608"]) == "✅ caught (B608)"
    assert baseline.cell(bug, False) == "❌ missed"
    assert baseline.cell(clean, False) == "✅ ok"
    assert baseline.cell(clean, True, ["I001"]) == "❌ false alarm (I001)"
    assert baseline.cell(bug, None) == "⚠️ error"


def test_build_markdown_contains_summary_and_cases():
    findings = {c["id"]: {"bandit": [], "ruff_basic": [], "ruff_strict": []} for c in CASES}
    findings["sql_injection"]["bandit"] = ["B608"]
    llm = {c["id"]: False for c in CASES}
    llm["off_by_one"] = True
    md = baseline.build_markdown(llm, findings)
    assert "| LLM (Groq) | 1/12 | 0/6 |" in md
    assert "| Bandit | 1/12 | 0/6 |" in md
    assert "Only the LLM caught: `off_by_one`" in md
    assert "Only the static tools caught: `sql_injection`" in md
    assert "`sql_injection` |" in md


# ---------- real tools (pinned versions) ----------
@pytest.fixture(scope="module")
def real_findings():
    try:
        return baseline.run_tools(CASES)
    except RuntimeError as e:
        # Locally, a locked-down machine may block ruff.exe: skip. In CI this must pass.
        if os.environ.get("CI"):
            raise
        pytest.skip(f"static tools cannot run here: {e}")


def test_real_tools_headline_numbers(real_findings):
    flagged = baseline.flagged_by_tool(real_findings)
    assert baseline.summarize(flagged["bandit"]) == (6, 12, 0, 6)
    assert baseline.summarize(flagged["ruff_basic"]) == (1, 12, 0, 6)
    assert baseline.summarize(flagged["ruff_strict"]) == (8, 12, 0, 6)
    assert baseline.summarize(flagged["tools"]) == (8, 12, 0, 6)


def test_real_tools_never_catch_division_by_zero(real_findings):
    f = real_findings["division_by_zero"]
    assert not (f["bandit"] or f["ruff_basic"] or f["ruff_strict"])