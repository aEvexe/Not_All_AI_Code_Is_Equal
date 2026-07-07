"""
Build the comparison tables (defects / complexity / security) across all authors,
test each AI author against the Human baseline, and print plain-English conclusions.

Reads the per-author summaries written by analyze.py (4_Results/<lang>/<field>.json).

Significance (no per-sample data needed — computed from summary stats):
  - proportions (% defective, % vulnerable): two-proportion z-test
  - means (defects/sample, NLOC, CCN, tokens): Welch's t-test from mean/std/n
  p-values use a normal approximation (fine for n in the hundreds); * = p<0.05.

Usage:
  python 3_Analysis/compare.py --lang python
  python 3_Analysis/compare.py --lang java
"""

import argparse
import glob
import json
import math
import os

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
BASELINE = "human_code"


def _phi(z):  # standard normal CDF
    return 0.5 * (1 + math.erf(z / math.sqrt(2)))


def two_sided_p(z):
    return 2 * (1 - _phi(abs(z)))


def prop_z_p(c1, n1, c2, n2):
    """Two-proportion z-test p-value (group1 vs group2)."""
    if not n1 or not n2:
        return None
    p1, p2 = c1 / n1, c2 / n2
    p = (c1 + c2) / (n1 + n2)
    se = math.sqrt(p * (1 - p) * (1 / n1 + 1 / n2))
    if se == 0:
        return 1.0
    return two_sided_p((p1 - p2) / se)


def welch_p(m1, s1, n1, m2, s2, n2):
    """Welch's t-test p-value via normal approx (large-n)."""
    if not n1 or not n2:
        return None
    se = math.sqrt((s1 * s1) / n1 + (s2 * s2) / n2)
    if se == 0:
        return 1.0
    return two_sided_p((m1 - m2) / se)


def star(p):
    return "*" if (p is not None and p < 0.05) else " "


def load(lang):
    out = {}
    for fp in glob.glob(os.path.join(ROOT, "4_Results", lang, "data", "*.json")):
        d = json.load(open(fp))
        out[d["field"]] = d
    return out


def order(fields):
    pref = ["human_code", "claude_code", "gemini_pro_code", "local_code", "chatgpt_code", "dsc_code", "qwen_code"]
    return [f for f in pref if f in fields] + [f for f in fields if f not in pref]


def short(f):
    return f.replace("_code", "")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--lang", required=True, choices=["python", "java"])
    args = ap.parse_args()
    data = load(args.lang)
    if not data:
        print(f"No summaries in 4_Results/{args.lang}/ — run analyze.py first.")
        return
    if BASELINE not in data:
        print(f"No {BASELINE} baseline found; comparisons need it.")
    fields = order(list(data))
    base = data.get(BASELINE)
    W = 14
    line = "-" * (16 + W * len(fields))

    def row(label, vals):
        print(f"{label:16}" + "".join(f"{v:>{W}}" for v in vals))

    print(f"\n{'='*60}\n  HUMAN vs AI — {args.lang.upper()}  (* = significant vs human, p<0.05)\n{'='*60}")
    print(f"authors: {', '.join(short(f) for f in fields)}\n")

    # ---- DEFECTS ----
    if any("defects" in data[f] for f in fields):
        print("### DEFECTS")
        row("", [short(f) for f in fields])
        print(line)
        row("samples", [data[f].get("defects", {}).get("n_samples", "-") for f in fields])
        # % defective (+ z-test vs human)
        vals = []
        for f in fields:
            d = data[f].get("defects", {})
            s = ""
            if base and f != BASELINE:
                bd = base["defects"]
                p = prop_z_p(d.get("defective_samples", 0), d.get("n_samples", 0),
                             bd.get("defective_samples", 0), bd.get("n_samples", 0))
                s = star(p)
            vals.append(f"{d.get('defective_pct','-')}%{s}")
        row("% defective", vals)
        # defects/sample (Welch, std approximated as sqrt(mean) Poisson-ish if absent)
        vals = []
        for f in fields:
            d = data[f].get("defects", {})
            vals.append(f"{d.get('avg_defects_per_sample','-')}")
        row("defects/sample", vals)
        if args.lang == "python":
            row("% syntax err", [f"{data[f].get('defects',{}).get('syntax_error_pct','-')}%" for f in fields])
        # ODC categories
        cats = ["Algorithm", "Interface", "Assignment", "Checking", "Function/Class/Object", "Timing"]
        for c in cats:
            present = any(c in data[f].get("defects", {}).get("odc_distribution", {}) for f in fields)
            if present:
                row("  " + c[:14], [data[f].get("defects", {}).get("odc_distribution", {}).get(c, 0) for f in fields])
        print()

    # ---- COMPLEXITY ----
    if any("complexity" in data[f] for f in fields):
        print("### COMPLEXITY  (avg; * = sig. vs human)")
        row("", [short(f) for f in fields])
        print(line)
        for metric, lbl in [("nloc", "NLOC"), ("ccn", "cyclomatic"),
                            ("token_count", "tokens"), ("function_name_length", "name len")]:
            vals = []
            for f in fields:
                c = data[f].get("complexity", {})
                m = c.get(metric, {})
                s = ""
                if base and f != BASELINE:
                    bc = base["complexity"][metric]
                    p = welch_p(m.get("avg", 0), m.get("std", 0), c.get("n_functions", 0),
                                bc.get("avg", 0), bc.get("std", 0), base["complexity"].get("n_functions", 0))
                    s = star(p)
                vals.append(f"{m.get('avg','-')}{s}")
            row(lbl, vals)
        row("# functions", [data[f].get("complexity", {}).get("n_functions", "-") for f in fields])
        print()

    # ---- SECURITY ----
    if any("security" in data[f] and data[f]["security"].get("available") for f in fields):
        print("### SECURITY")
        row("", [short(f) for f in fields])
        print(line)
        vals = []
        for f in fields:
            s = data[f].get("security", {})
            mark = ""
            if base and f != BASELINE and base.get("security", {}).get("available"):
                bs = base["security"]
                p = prop_z_p(s.get("vulnerable_samples", 0), s.get("n_samples", 0),
                             bs.get("vulnerable_samples", 0), bs.get("n_samples", 0))
                mark = star(p)
            vals.append(f"{s.get('vulnerable_pct','-')}%{mark}")
        row("% vulnerable", vals)
        row("total issues", [data[f].get("security", {}).get("total_issues", "-") for f in fields])
        print()

    # ---- CONCLUSIONS ----
    if base:
        print("### CONCLUSIONS (vs Human baseline)")
        for f in fields:
            if f == BASELINE:
                continue
            bits = []
            d, bd = data[f].get("defects", {}), base.get("defects", {})
            if d and bd:
                p = prop_z_p(d.get("defective_samples", 0), d.get("n_samples", 0),
                             bd.get("defective_samples", 0), bd.get("n_samples", 0))
                cmp = "fewer" if d.get("defective_pct", 0) < bd.get("defective_pct", 0) else "more"
                sig = "significant" if (p and p < 0.05) else "n.s."
                bits.append(f"{cmp} defective samples ({d.get('defective_pct')}% vs {bd.get('defective_pct')}%, {sig})")
            c, bc = data[f].get("complexity", {}), base.get("complexity", {})
            if c and bc:
                cmp = "simpler" if c.get("ccn", {}).get("avg", 0) < bc.get("ccn", {}).get("avg", 0) else "more complex"
                bits.append(f"{cmp} (CCN {c.get('ccn',{}).get('avg')} vs {bc.get('ccn',{}).get('avg')})")
            s, bs = data[f].get("security", {}), base.get("security", {})
            if s.get("available") and bs.get("available"):
                cmp = "fewer" if s.get("vulnerable_pct", 0) < bs.get("vulnerable_pct", 0) else "more"
                bits.append(f"{cmp} vulnerabilities ({s.get('vulnerable_pct')}% vs {bs.get('vulnerable_pct')}%)")
            print(f"  • {short(f)}: " + "; ".join(bits))
    print()


if __name__ == "__main__":
    main()
