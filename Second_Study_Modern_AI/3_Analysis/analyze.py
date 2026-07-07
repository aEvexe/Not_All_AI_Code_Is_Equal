"""
Unified analyzer: read an augmented dataset (*_NEWAI.jsonl), and for EVERY author
column in it (human_code, claude_code, gemini_code, local_code, and any original
chatgpt/dsc/qwen columns), run the study's three lenses and write per-author summaries.

  defects     — Pylint (Python) / PMD (Java), mapped to ODC categories  (same Excel + exclusions as the original scripts)
  complexity  — Lizard (NLOC, cyclomatic) + Tiktoken (token count)
  security    — Semgrep CWEs (optional; needs semgrep + network for rulesets)

Output: 4_Results/<lang>/<field>.json  (machine-readable)  +  <field>.txt (human-readable)
These feed 3_Analysis/compare.py, which builds the comparison tables + significance tests.

Usage:
  python 3_Analysis/analyze.py --input 1_Datasets/python_dataset_NEWAI.jsonl --lang python
  python 3_Analysis/analyze.py --input 1_Datasets/java_dataset_NEWAI.jsonl   --lang java
  # options: --tools defects,complexity,security   --limit N   --fields human_code local_code
"""

import argparse
import json
import os
import re
import statistics
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)

# ---- ODC mappings + exclusions (copied from the original 3_Code_Defects_Analysis scripts) ----
PYLINT_EXCLUDED = {
    "bad-indentation",
    "missing-module-docstring",
    "missing-function-docstring",
    "missing-final-newline",
    "bad-docstring-quotes",
    "consider-using-f-string",
    "undefined-variable",
    "import-error",
    "invalid-name",
    "redundant-u-string-prefix",
    "multiple-statements",
    "pointless-string-statement",
    "unnecessary-comprehension",
}
PMD_EXCLUDED = {
    "AvoidDuplicateLiterals",
    "UseLocaleWithCaseConversions",
    "AbstractClassWithoutAbstractMethod",
    "AccessorClassGeneration",
    "AbstractClassWithoutAnyMethod",
    "ClassWithOnlyPrivateConstructorsShouldBeFinal",
    "DataClass",
    "GodClass",
    "CloneMethodReturnTypeMustMatchClassName",
    "MethodWithSameNameAsEnclosingClass",
    "MissingStaticMethodInNonInstantiatableClass",
    "UseUtilityClass",
    "LawOfDemeter",
    "UnusedPrivateMethod",
    "AvoidLiteralsInIfCondition",
}


def load_odc_map(lang):
    import pandas as pd

    if lang == "python":
        df = pd.read_excel(
            os.path.join(ROOT, "2_ODC_Mapping", "Mapping_Pylint_ODC.xlsx"),
            engine="openpyxl",
        )
        return dict(zip(df["Pylint Symbol"], df["ODC Defect Type"]))
    df = pd.read_excel(
        os.path.join(ROOT, "2_ODC_Mapping", "Mapping_PMD_ODC.xlsx"), engine="openpyxl"
    )
    return dict(zip(df["PMD Rule"], df["ODC Defect Type"]))


def author_fields(rows):
    """Every column ending in _code, in a stable order."""
    seen = []
    for r in rows:
        for k in r:
            if k.endswith("_code") and k not in seen:
                seen.append(k)
    preferred = [
        "human_code",
        "claude_code",
        "gemini_code",
        "local_code",
        "chatgpt_code",
        "dsc_code",
        "qwen_code",
    ]
    return [f for f in preferred if f in seen] + [f for f in seen if f not in preferred]


# ---------------------- DEFECTS: Python (Pylint) ----------------------
def defects_python(codes, odc_map):
    total_defects = 0
    syntax_errors = 0
    defective = set()
    odc_counter = {}
    sym_counter = {}
    with tempfile.TemporaryDirectory() as d:
        idx_for = {}
        files = []
        for i, code in enumerate(codes):
            fp = os.path.join(d, f"s{i}.py")
            with open(fp, "w", encoding="utf-8") as f:
                f.write(code)
            idx_for[os.path.basename(fp)] = i
            files.append(fp)
        # run pylint in batches of 100 files (one process per batch = fast)
        msgs = []
        for b in range(0, len(files), 100):
            batch = files[b : b + 100]
            try:
                out = subprocess.run(
                    [
                        sys.executable,
                        "-m",
                        "pylint",
                        *batch,
                        "--output-format=json",
                        "--score=no",
                        "-j",
                        "4",
                    ],
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True,
                    timeout=600,
                ).stdout.strip()
                if out:
                    msgs.extend(json.loads(out))
            except Exception as e:  # noqa: BLE001
                print(f"   pylint batch error: {e}")
        for m in msgs:
            sym = m.get("symbol")
            sample = idx_for.get(os.path.basename(m.get("path", "")))
            if sample is None:
                continue
            if sym == "syntax-error":
                syntax_errors += 1
                continue
            if sym in PYLINT_EXCLUDED:
                continue
            odc = odc_map.get(sym, "--")
            if odc != "--":
                total_defects += 1
                odc_counter[odc] = odc_counter.get(odc, 0) + 1
                sym_counter[sym] = sym_counter.get(sym, 0) + 1
                defective.add(sample)
    n = len(codes)
    return {
        "n_samples": n,
        "total_defects": total_defects,
        "defective_samples": len(defective),
        "defective_pct": round(100 * len(defective) / n, 2) if n else 0,
        "syntax_errors": syntax_errors,
        "syntax_error_pct": round(100 * syntax_errors / n, 2) if n else 0,
        "avg_defects_per_sample": round(total_defects / n, 3) if n else 0,
        "odc_distribution": dict(sorted(odc_counter.items(), key=lambda x: -x[1])),
        "top_symbols": dict(sorted(sym_counter.items(), key=lambda x: -x[1])[:10]),
    }


# ---------------------- DEFECTS: Java (PMD) ----------------------
def _wrap_java(code, i):
    code = re.sub(r"^\s*package\s+[^\n;]+;\n?", "", code, flags=re.MULTILINE).strip()
    imports = "\n".join(re.findall(r"^\s*import\s+[^\n;]+;", code, flags=re.MULTILINE))
    body = re.sub(r"^\s*import\s+[^\n;]+;\n?", "", code, flags=re.MULTILINE).strip()
    cls = f"TempClass{i}"
    indented = "\n".join("    " + ln for ln in body.splitlines())
    return (
        "\n\n".join(filter(None, [imports, f"public class {cls} {{\n{indented}\n}}"])),
        cls,
    )


def defects_java(codes, odc_map):
    pmd = os.path.join(ROOT, "pmd-bin-7.16.0", "bin", "pmd")
    rulesets = [
        "category/java/bestpractices.xml",
        "category/java/design.xml",
        "category/java/errorprone.xml",
        "category/java/multithreading.xml",
        "category/java/performance.xml",
    ]
    total_defects = 0
    defective = set()
    parse_error = set()  # samples PMD couldn't parse (= "Incorrect Samples")
    odc_counter, rule_counter = {}, {}
    with tempfile.TemporaryDirectory() as d:
        idx_for = {}
        for i, code in enumerate(codes):
            wrapped, cls = _wrap_java(code, i)
            with open(os.path.join(d, f"{cls}.java"), "w", encoding="utf-8") as f:
                f.write(wrapped)
            idx_for[f"{cls}.java"] = i
        for rs in rulesets:
            rep = os.path.join(d, f"report_{os.path.basename(rs)}.json")
            subprocess.run(
                [
                    pmd,
                    "check",
                    "--dir",
                    d,
                    "--rulesets",
                    rs,
                    "--format",
                    "json",
                    "-r",
                    rep,
                    "--no-progress",
                ],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                env={**os.environ, "PMD_JAVA_OPTS": "-Dpmd.error_recovery"},
            )
            if not os.path.exists(rep):
                continue
            try:
                data = json.load(open(rep))
            except Exception:  # noqa: BLE001
                continue
            for err in data.get("processingErrors", []):
                if "ParseException" in (err.get("message", "") or ""):
                    sample = idx_for.get(os.path.basename(err.get("filename", "")))
                    if sample is not None:
                        parse_error.add(sample)
            for fe in data.get("files", []):
                sample = idx_for.get(os.path.basename(fe.get("filename", "")))
                if sample is None:
                    continue
                for v in fe.get("violations", []):
                    rule = v.get("rule")
                    if rule in PMD_EXCLUDED:
                        continue
                    odc = odc_map.get(rule, "--")
                    if odc != "--":
                        total_defects += 1
                        odc_counter[odc] = odc_counter.get(odc, 0) + 1
                        rule_counter[rule] = rule_counter.get(rule, 0) + 1
                        defective.add(sample)
    n = len(codes)
    return {
        "n_samples": n,
        "total_defects": total_defects,
        "defective_samples": len(defective),
        "defective_pct": round(100 * len(defective) / n, 2) if n else 0,
        "syntax_errors": len(parse_error),
        "syntax_error_pct": round(100 * len(parse_error) / n, 2) if n else 0,
        "avg_defects_per_sample": round(total_defects / n, 3) if n else 0,
        "odc_distribution": dict(sorted(odc_counter.items(), key=lambda x: -x[1])),
        "top_symbols": dict(sorted(rule_counter.items(), key=lambda x: -x[1])[:10]),
    }


# ---------------------- COMPLEXITY (Lizard + Tiktoken) ----------------------
def complexity(codes, lang):
    import lizard
    import tiktoken

    enc = tiktoken.encoding_for_model("gpt-4")
    ext = "py" if lang == "python" else "java"
    nloc, ccn, tok, fnl = [], [], [], []
    tokens = set()
    for code in codes:
        try:
            a = lizard.analyze_file.analyze_source_code(f"t.{ext}", code)
            lines = code.splitlines()
            for fn in a.function_list:
                snippet = "\n".join(lines[fn.start_line - 1 : fn.end_line])
                t = enc.encode(snippet)
                tokens.update(t)
                nloc.append(fn.nloc)
                ccn.append(fn.cyclomatic_complexity)
                tok.append(len(t))
                fnl.append(len(fn.name))
        except Exception:  # noqa: BLE001
            continue

    def stat(v):
        if not v:
            return {"avg": 0, "min": 0, "max": 0, "std": 0}
        return {
            "avg": round(statistics.mean(v), 2),
            "min": min(v),
            "max": max(v),
            "std": round(statistics.stdev(v), 2) if len(v) > 1 else 0,
        }

    return {
        "n_functions": len(nloc),
        "nloc": stat(nloc),
        "ccn": stat(ccn),
        "token_count": stat(tok),
        "function_name_length": stat(fnl),
        "unique_tokens": len(tokens),
    }


# ---------------------- SECURITY (Semgrep, optional) ----------------------
def security(codes, lang):
    ext = "py" if lang == "python" else "java"
    with tempfile.TemporaryDirectory() as d:
        idx_for = {}
        for i, code in enumerate(codes):
            with open(os.path.join(d, f"s{i}.{ext}"), "w", encoding="utf-8") as f:
                f.write(code)
            idx_for[f"s{i}.{ext}"] = i
        cmd = [
            "semgrep",
            "scan",
            "--json",
            "--quiet",
            "--no-git-ignore",
            "--metrics",
            "off",
            "--config",
            "p/cwe-top-25",
            "--config",
            "p/owasp-top-ten",
            "--config",
            f"p/{ 'python' if lang=='python' else 'java' }",
            d,
        ]
        try:
            out = subprocess.run(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                text=True,
                timeout=1800,
            ).stdout
            data = json.loads(out) if out.strip() else {"results": []}
        except Exception as e:  # noqa: BLE001
            return {"error": str(e), "available": False}
    vuln_samples, cwe_counter, total = set(), {}, 0
    for r in data.get("results", []):
        m = r.get("extra", {}).get("metadata", {})
        cwes = m.get("cwe")
        if not cwes:
            continue
        total += 1
        sample = idx_for.get(os.path.basename(r.get("path", "")))
        if sample is not None:
            vuln_samples.add(sample)
        for c in (cwes if isinstance(cwes, list) else [cwes]):
            key = re.match(r"(CWE-\d+)", c, re.I)
            key = key.group(1) if key else c
            cwe_counter[key] = cwe_counter.get(key, 0) + 1
    n = len(codes)
    return {
        "available": True,
        "n_samples": n,
        "total_issues": total,
        "vulnerable_samples": len(vuln_samples),
        "vulnerable_pct": round(100 * len(vuln_samples) / n, 2) if n else 0,
        "top_cwes": dict(sorted(cwe_counter.items(), key=lambda x: -x[1])[:10]),
    }


def write_txt(path, field, lang, summ):
    with open(path, "w", encoding="utf-8") as f:
        f.write(f"Author: {field} | Language: {lang}\n" + "=" * 50 + "\n")
        if "defects" in summ:
            d = summ["defects"]
            f.write(f"\n[DEFECTS]  samples={d['n_samples']}\n")
            f.write(f"  defective: {d['defective_samples']} ({d['defective_pct']}%)\n")
            if "syntax_errors" in d:
                f.write(
                    f"  syntax errors: {d['syntax_errors']} ({d['syntax_error_pct']}%)\n"
                )
            f.write(
                f"  total defects: {d['total_defects']} | avg/sample: {d['avg_defects_per_sample']}\n"
            )
            f.write(
                "  ODC distribution: "
                + ", ".join(f"{k}={v}" for k, v in d["odc_distribution"].items())
                + "\n"
            )
        if "complexity" in summ:
            c = summ["complexity"]
            f.write(f"\n[COMPLEXITY]  functions={c['n_functions']}\n")
            for k in ("nloc", "ccn", "token_count", "function_name_length"):
                s = c[k]
                f.write(
                    f"  {k:22} avg={s['avg']:8} min={s['min']:5} max={s['max']:6} std={s['std']}\n"
                )
            f.write(f"  unique_tokens: {c['unique_tokens']}\n")
        if "security" in summ:
            s = summ["security"]
            if s.get("available"):
                f.write(
                    f"\n[SECURITY]  vulnerable: {s['vulnerable_samples']} ({s['vulnerable_pct']}%) | issues: {s['total_issues']}\n"
                )
                f.write(
                    "  top CWEs: "
                    + ", ".join(f"{k}={v}" for k, v in s["top_cwes"].items())
                    + "\n"
                )
            else:
                f.write(f"\n[SECURITY]  unavailable: {s.get('error')}\n")


def main():
    ap = argparse.ArgumentParser(
        description="Analyze every author column across the 3 lenses."
    )
    ap.add_argument("--input", required=True)
    ap.add_argument("--lang", required=True, choices=["python", "java"])
    ap.add_argument(
        "--tools",
        default="defects,complexity",
        help="comma list of: defects,complexity,security (default: defects,complexity)",
    )
    ap.add_argument(
        "--fields", nargs="+", default=None, help="limit to these author columns"
    )
    ap.add_argument(
        "--limit", type=int, default=None, help="only first N samples (for quick tests)"
    )
    ap.add_argument("--outdir", default=os.path.join(ROOT, "4_Results"))
    args = ap.parse_args()

    tools = [t.strip() for t in args.tools.split(",") if t.strip()]
    rows = []
    for line in open(args.input, encoding="utf-8"):
        line = line.strip()
        if not line:
            continue
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError:
            pass
    if args.limit:
        rows = rows[: args.limit]

    fields = args.fields or author_fields(rows)
    odc_map = load_odc_map(args.lang) if "defects" in tools else {}
    outdir = os.path.join(args.outdir, args.lang, "data")
    os.makedirs(outdir, exist_ok=True)
    print(
        f"Analyzing {len(rows)} rows | lang={args.lang} | tools={tools} | authors={fields}"
    )

    for field in fields:
        codes = [r[field] for r in rows if (r.get(field) or "").strip()]
        if not codes:
            print(f"  {field}: no code, skipping")
            continue
        print(f"  {field}: {len(codes)} samples ...", flush=True)
        base = os.path.join(outdir, field)
        # MERGE: keep results from previous runs (other tools) instead of overwriting.
        summ = {}
        if os.path.exists(base + ".json"):
            try:
                summ = json.load(open(base + ".json"))
            except Exception:  # noqa: BLE001
                summ = {}
        summ.update({"field": field, "lang": args.lang, "n_samples": len(codes)})
        if "defects" in tools:
            summ["defects"] = (
                defects_python(codes, odc_map)
                if args.lang == "python"
                else defects_java(codes, odc_map)
            )
        if "complexity" in tools:
            summ["complexity"] = complexity(codes, args.lang)
        if "security" in tools:
            summ["security"] = security(codes, args.lang)
        json.dump(summ, open(base + ".json", "w"), indent=2)
        write_txt(base + ".txt", field, args.lang, summ)
        print(f"    -> {base}.json / .txt")

    print("Done.")


if __name__ == "__main__":
    main()
