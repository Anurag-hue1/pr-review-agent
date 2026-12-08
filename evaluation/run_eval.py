import os, time, json
from reviewer.review import ask_llm
from evaluation.cases import CASES, make_diff

KEY = os.environ["GROQ_API_KEY"]


def review(diff):
    for attempt in range(4):
        try:
            return ask_llm(diff, KEY)
        except Exception as e:
            print("   retrying after error:", str(e)[:100])
            time.sleep(10 * (attempt + 1))
    return None


rows = []
for c in CASES:
    res = review(make_diff(c["file"], c["code"]))
    if res is None:
        print(f'{c["id"]:22} ERROR')
        rows.append({"id": c["id"], "bug": c["bug"], "error": True})
        continue
    issues = res.get("issues", [])
    text = " ".join(f'{i.get("problem", "")} {i.get("suggestion", "")}' for i in issues).lower()
    if c["bug"]:
        ok = any(k in text for k in c["keywords"])
        print(f'{c["id"]:22} bug   -> {"CAUGHT" if ok else "MISSED"}')
    else:
        ok = any(str(i.get("severity", "")).lower() in ("high", "medium") for i in issues)
        print(f'{c["id"]:22} clean -> {"FALSE ALARM" if ok else "ok"}')
    rows.append({"id": c["id"], "bug": c["bug"], "result": ok, "issues": issues})
    time.sleep(3)

done = [r for r in rows if not r.get("error")]
bugs = [r for r in done if r["bug"]]
clean = [r for r in done if not r["bug"]]
caught = sum(r["result"] for r in bugs)
alarms = sum(r["result"] for r in clean)
print()
print(f"Bugs caught:  {caught}/{len(bugs)}")
print(f"False alarms: {alarms}/{len(clean)} clean snippets")
os.makedirs("evaluation", exist_ok=True)
with open("evaluation/results.json", "w") as f:
    json.dump(rows, f, indent=2)