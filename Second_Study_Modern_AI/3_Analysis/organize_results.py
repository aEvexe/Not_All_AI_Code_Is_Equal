"""
Build a clean, browsable results tree (mirroring the original study's 6_Results
layout) from the machine-readable per-author JSON written by analyze.py.

Reads : 4_Results/<lang>/data/<author>_code.json
Writes: 4_Results/<lang>/defects/<Lang>_<author>.txt
        4_Results/<lang>/vulnerabilities/<Lang>_Security_<author>.txt
        4_Results/<lang>/complexity/<Lang>_<author>.txt

Run after analyze.py (run_all.sh does this automatically):
    python3 3_Analysis/organize_results.py
"""
import glob
import json
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RESULTS = os.path.join(ROOT, "4_Results")
LANGS = ["python", "java"]


def short(field):
    """human_code -> human"""
    return field.replace("_code", "")


def write_defects(path, lang, author, d):
    with open(path, "w") as f:
        f.write(f"{author.capitalize()} — {lang.capitalize()} defects (n={d['n_samples']})\n")
        f.write("=" * 50 + "\n")
        f.write(f"defective samples : {d['defective_samples']} ({d['defective_pct']}%)\n")
        f.write(f"syntax errors     : {d['syntax_errors']} ({d['syntax_error_pct']}%)\n")
        f.write(f"total defects     : {d['total_defects']} | avg/sample: {d['avg_defects_per_sample']}\n")
        f.write("\nODC defect-type distribution:\n")
        for k, v in d.get("odc_distribution", {}).items():
            f.write(f"  {k:<26} {v}\n")
        if d.get("top_symbols"):
            f.write("\ntop rule symbols:\n")
            for k, v in d["top_symbols"].items():
                f.write(f"  {k:<26} {v}\n")


def write_security(path, lang, author, s):
    with open(path, "w") as f:
        f.write(f"{author.capitalize()} — {lang.capitalize()} security (n={s.get('n_samples','?')}, Semgrep)\n")
        f.write("=" * 50 + "\n")
        if not s.get("available", True):
            f.write(f"unavailable: {s.get('error')}\n")
            return
        f.write(f"vulnerable samples : {s['vulnerable_samples']} ({s['vulnerable_pct']}%)\n")
        f.write(f"total issues       : {s['total_issues']}\n")
        f.write("\ntop CWEs:\n")
        for k, v in s.get("top_cwes", {}).items():
            f.write(f"  {k:<14} {v}\n")


def write_complexity(path, lang, author, c):
    with open(path, "w") as f:
        f.write(f"{author.capitalize()} — {lang.capitalize()} complexity (functions={c['n_functions']})\n")
        f.write("=" * 50 + "\n")
        for metric in ["nloc", "ccn", "token_count", "function_name_length"]:
            m = c[metric]
            f.write(f"  {metric:<22} avg={m['avg']:>8} min={m['min']:>5} max={m['max']:>6} std={m['std']}\n")
        f.write(f"  unique_tokens          {c['unique_tokens']}\n")


def main():
    for lang in LANGS:
        data_dir = os.path.join(RESULTS, lang, "data")
        jsons = sorted(glob.glob(os.path.join(data_dir, "*.json")))
        if not jsons:
            print(f"skip {lang} — no data in {data_dir}")
            continue
        for sub in ("defects", "vulnerabilities", "complexity"):
            os.makedirs(os.path.join(RESULTS, lang, sub), exist_ok=True)
        L = lang.capitalize()
        for fp in jsons:
            d = json.load(open(fp))
            a = short(d["field"])
            if "defects" in d:
                write_defects(os.path.join(RESULTS, lang, "defects", f"{L}_{a}.txt"), lang, a, d["defects"])
            if "security" in d:
                write_security(os.path.join(RESULTS, lang, "vulnerabilities", f"{L}_Security_{a}.txt"), lang, a, d["security"])
            if "complexity" in d:
                write_complexity(os.path.join(RESULTS, lang, "complexity", f"{L}_{a}.txt"), lang, a, d["complexity"])
        print(f"organized {lang}: {len(jsons)} authors -> defects/ vulnerabilities/ complexity/")


if __name__ == "__main__":
    main()
