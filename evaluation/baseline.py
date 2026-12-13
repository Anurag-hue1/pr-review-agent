"""Static-analysis baseline: run bandit and ruff on the same 18 cases as the LLM eval.

Usage (from the repo root):
    python -m evaluation.baseline

Reads  evaluation/results.json  (saved LLM run, no API call needed)
Writes evaluation/baseline_results.json and evaluation/RESULTS.md
"""
import json
import os
import subprocess
import sys
import tempfile

from evaluation.cases import CASES

RESULTS_JSON = "evaluation/results.json"
OUT_JSON = "evaluation/baseline_results.json"
OUT_MD = "evaluation/RESULTS.md"

# Rule sets are explicit so results do not change when ruff changes its defaults.
RUFF_BASIC = "E,F"                       # pycodestyle errors + pyflakes
RUFF_STRICT = "E,F,B,S,BLE,SIM"          # + bugbear, bandit rules, blind-except, simplify

TOOLS = ["bandit", "ruff_basic", "ruff_strict"]
LABELS = {
    "llm": "LLM",
    "bandit": "Bandit",
    "ruff_basic": f"Ruff ({RUFF_BASIC})",
    "ruff_strict": "Ruff strict",
}


# ---------- running the tools ----------
def _run(cmd):
    """Run a command and return stdout. Both tools exit 1 when they find issues."""
    try:
        p = subprocess.run(cmd, capture_output=True, text=True)
    except OSError as e:
        raise RuntimeError(f"could not start {cmd[2]}: {e}") from e
    if p.returncode not in (0, 1):
        raise RuntimeError(f"{cmd[2]} failed (exit {p.returncode}): {p.stderr[:300]}")
    return p.stdout


def run_bandit(path):
    out = _run([sys.executable, "-m", "bandit", "-f", "json", "-q", path])
    data = json.loads(out) if out.strip() else {}
    return [r["test_id"] for r in data.get("results", [])]


def run_ruff(path, select):
    out = _run([sys.executable, "-m", "ruff", "check", "--isolated", "--no-cache",
                "--select", select, "--output-format", "json", path])
    return [r["code"] for r in json.loads(out)] if out.strip() else []


def write_case(root, case):
    path = os.path.join(root, case["file"])
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(case["code"].strip("\n") + "\n")
    return path


def run_tools(cases):
    """Return {case_id: {tool: [rule ids]}}."""
    findings = {}
    with tempfile.TemporaryDirectory() as root:
        for c in cases:
            path = write_case(root, c)
            findings[c["id"]] = {
                "bandit": run_bandit(path),
                "ruff_basic": run_ruff(path, RUFF_BASIC),
                "ruff_strict": run_ruff(path, RUFF_STRICT),
            }
    return findings


# ---------- scoring ----------
def load_llm(path=RESULTS_JSON):
    """Saved LLM run -> {case_id: flagged}. 'flagged' = caught (bug) / false alarm (clean)."""
    if not os.path.exists(path):
        return {}
    with open(path, encoding="utf-8") as f:
        rows = json.load(f)
    return {r["id"]: None if r.get("error") else bool(r["result"]) for r in rows}


def flagged_by_tool(findings):
    flagged = {t: {cid: bool(f[t]) for cid, f in findings.items()} for t in TOOLS}
    flagged["tools"] = {cid: bool(f["bandit"] or f["ruff_strict"]) for cid, f in findings.items()}
    return flagged


def summarize(flagged, cases=CASES):
    """flagged: {case_id: bool|None} -> (bugs_caught, n_bugs, false_alarms, n_clean)."""
    bugs = [c for c in cases if c["bug"]]
    clean = [c for c in cases if not c["bug"]]
    caught = sum(flagged.get(c["id"]) is True for c in bugs)
    alarms = sum(flagged.get(c["id"]) is True for c in clean)
    return caught, len(bugs), alarms, len(clean)


def union(*maps):
    ids = set().union(*maps)
    return {i: any(m.get(i) is True for m in maps) for i in ids}


# ---------- report ----------
def cell(case, flagged, rules=None):
    if flagged is None:
        return "⚠️ error"
    ok = flagged if case["bug"] else not flagged
    mark = "✅" if ok else "❌"
    if case["bug"]:
        text = "caught" if flagged else "missed"
    else:
        text = "false alarm" if flagged else "ok"
    extra = f" ({', '.join(sorted(set(rules)))})" if rules else ""
    return f"{mark} {text}{extra}"


def build_markdown(llm, findings, cases=CASES):
    flagged = flagged_by_tool(findings)
    flagged["llm"] = llm
    flagged["llm+tools"] = union(llm, flagged["tools"])

    rows = [
        ("LLM (Groq)", "llm"),
        ("Bandit", "bandit"),
        (f"Ruff ({RUFF_BASIC})", "ruff_basic"),
        (f"Ruff strict ({RUFF_STRICT})", "ruff_strict"),
        ("Bandit + Ruff strict (either flags)", "tools"),
        ("LLM + Bandit + Ruff strict (any flags)", "llm+tools"),
    ]
    out = ["## Results on the 18 hand-written cases", "",
           "| Reviewer | Bugs caught (of 12) | False alarms (of 6) |",
           "|---|---|---|"]
    for name, key in rows:
        caught, nb, alarms, nc = summarize(flagged[key], cases)
        out.append(f"| {name} | {caught}/{nb} | {alarms}/{nc} |")

    out += ["", "## Per case", "",
            "| Case | LLM | Bandit | Ruff (E,F) | Ruff strict |", "|---|---|---|---|---|"]
    for c in cases:
        f = findings[c["id"]]
        out.append("| `{}` | {} | {} | {} | {} |".format(
            c["id"],
            cell(c, llm.get(c["id"])),
            cell(c, flagged["bandit"][c["id"]], f["bandit"]),
            cell(c, flagged["ruff_basic"][c["id"]], f["ruff_basic"]),
            cell(c, flagged["ruff_strict"][c["id"]], f["ruff_strict"])))

    bugs = [c["id"] for c in cases if c["bug"]]
    only_llm = [b for b in bugs if llm.get(b) and not flagged["tools"][b]]
    only_tools = [b for b in bugs if flagged["tools"][b] and not llm.get(b)]
    nobody = [b for b in bugs if not flagged["llm+tools"][b]]
    fmt = lambda xs: ", ".join(f"`{x}`" for x in xs) or "none"
    out += ["", f"- Only the LLM caught: {fmt(only_llm)}",
            f"- Only the static tools caught: {fmt(only_tools)}",
            f"- Nobody caught: {fmt(nobody)}", "",
            "How scored: a tool 'catches' a bug if it reports any finding on a buggy snippet "
            "(lenient, it is not checked that the finding is the seeded bug) and 'false-alarms' "
            "if it reports anything on a clean one. The LLM 'catches' a bug if its issue text "
            "contains one of the case's keywords, and false-alarms on a high/medium issue "
            "(see `run_eval.py`). Single run, 18 snippets: indicative, not statistically solid."]
    return "\n".join(out) + "\n"


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    llm = load_llm()
    findings = run_tools(CASES)
    md = build_markdown(llm, findings)
    with open(OUT_JSON, "w", encoding="utf-8") as f:
        json.dump(findings, f, indent=2)
    with open(OUT_MD, "w", encoding="utf-8") as f:
        f.write(md)
    print(md)


if __name__ == "__main__":
    main()