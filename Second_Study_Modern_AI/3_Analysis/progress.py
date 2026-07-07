"""Live generation dashboard. Run: python3 3_Analysis/progress.py"""
import json, os, subprocess

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TARGET = 500
FILES = [("PYTHON", "1_Datasets/python_dataset_NEWAI.jsonl"),
         ("JAVA",   "1_Datasets/java_dataset_NEWAI.jsonl")]
MODELS = ["local", "gemini", "claude"]
NOTE = {"gemini": "← later (off-peak)", "claude": "← pending"}


def cnt(path, field):
    if not os.path.exists(path):
        return None
    n = 0
    for line in open(path, encoding="utf-8", errors="ignore"):
        line = line.strip()
        if not line:
            continue
        try:
            if (json.loads(line).get(field) or "").strip():
                n += 1
        except Exception:
            pass
    return n


def bar(c, total=TARGET, width=40):
    pct = (c / total) if total else 0
    return "[" + "#" * int(pct * width) + "-" * (width - int(pct * width)) + "]"


running = subprocess.run(["pgrep", "-f", "generate_ai_code"], capture_output=True).returncode == 0
fails = 0
if os.path.exists("/tmp/run_local.log"):
    fails = sum(1 for _ in open("/tmp/run_local.log", errors="ignore") if "FAILED" in _)

W = 60
print("\n " + "_" * W)
status = "RUNNING \U0001F7E2" if running else "stopped ⚪"
print(f"  {'GENERATION PROGRESS':<34}{status}  | {fails} failures")
print(" " + "_" * W)

overall_done = 0
for lang, rel in FILES:
    p = os.path.join(ROOT, rel)
    print(f"\n{lang}  (target {TARGET} per model)")
    for m in MODELS:
        c = cnt(p, m + "_code")
        if c is None:
            print(f"  {m:7} not started")
            continue
        if m == "local":
            overall_done += c
        pct = c / TARGET * 100
        left = TARGET - c
        note = NOTE.get(m, "") if c < TARGET else ""
        print(f"  {m:7} {bar(c)} {c}/{TARGET} ({pct:3.0f}%)  {left:>4} left  {note}")

total = TARGET * len(FILES)
left = total - overall_done
eta = left * 20 // 60
print("\n" + "-" * (W + 1))
print(f"LOCAL overall: {overall_done}/{total} ({overall_done/total*100:.0f}%)  |  {left} samples left")
print(f"rough ETA (local @ ~20s/sample): ~{eta} min (~{eta/60:.1f} hrs)\n")
