"""
Build an augmented dataset by generating code from each sample's `docstring` with
the configured models (Claude / "Codex" / Gemini / local), mirroring the original
study's per-model columns.

Input  JSONL row : {hm_index, docstring, human_code, ...}
Output JSONL row : {hm_index, docstring, human_code, <one column per generated model>}

MERGE + RESUME semantics (important):
  - The output is updated IN PLACE. Existing columns are PRESERVED.
  - Only the columns named by --models that are still missing/empty get generated.
  - So you can generate a subset now (e.g. gemini_code local_code) and add another
    model later (e.g. claude_code) WITHOUT losing the earlier columns.
  - Re-running after an interruption skips rows that already have all requested columns.

Usage:
    # now: just the free models
    python 0_Code_Generation/generate_ai_code.py \
        --input python_dataset.jsonl \
        --output 1_dataset_sample_100/python_dataset_NEWAI.jsonl \
        --lang python --sample 500 --models gemini_code local_code

    # later: fill in Claude into the SAME file (keeps gemini/local)
    python 0_Code_Generation/generate_ai_code.py \
        --input python_dataset.jsonl \
        --output 1_dataset_sample_100/python_dataset_NEWAI.jsonl \
        --lang python --sample 500 --models claude_code

Set API keys first (only for the cloud models you actually request):
    export ANTHROPIC_API_KEY=...   GEMINI_API_KEY=...
The local model needs Ollama running (no key).
"""

import argparse
import json
import os
import random
import sys
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed

from tqdm import tqdm

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import providers  # noqa: E402

ALL_FIELDS = list(providers.MODELS.keys())  # active columns


def _has(row, field):
    return bool(str(row.get(field) or "").strip())


def load_existing(output_path):
    """Return {hm_index: full_row} for whatever is already in the output (any completeness)."""
    existing = {}
    if not os.path.exists(output_path):
        return existing
    with open(output_path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            idx = row.get("hm_index")
            if idx is not None:
                existing[idx] = row
    return existing


def process_one(item, base_row, need_fields, language):
    """Generate only `need_fields`, merged onto base_row (existing columns preserved)."""
    out = dict(base_row)
    out.setdefault("hm_index", item.get("hm_index"))
    out.setdefault("docstring", item.get("docstring"))
    out.setdefault("human_code", item.get("human_code"))
    docstring = (item.get("docstring") or "").strip()
    for field in need_fields:
        if not docstring:
            out[field] = ""
            continue
        try:
            out[field] = providers.generate(field, docstring, language)
        except Exception as e:  # noqa: BLE001
            out[field] = ""  # leave empty so a later run retries this cell
            tqdm.write(f"[{item.get('hm_index')}] {field} FAILED: {type(e).__name__}: {e}")
    return out


def main():
    ap = argparse.ArgumentParser(description="Generate model code columns from docstrings (merge + resume).")
    ap.add_argument("--input", required=True, help="Source JSONL (must contain hm_index + docstring).")
    ap.add_argument("--output", required=True, help="Destination JSONL (augmented, updated in place).")
    ap.add_argument("--lang", required=True, choices=["python", "java"], help="Target language for generation.")
    ap.add_argument("--models", nargs="+", default=ALL_FIELDS, choices=ALL_FIELDS,
                    help="Which provider columns to generate this run (default: all active).")
    ap.add_argument("--sample", type=int, default=None,
                    help="Randomly sample N rows from the input (seeded; reproducible).")
    ap.add_argument("--seed", type=int, default=42, help="Random seed for --sample (default 42).")
    ap.add_argument("--limit", type=int, default=None, help="Only process the first N (after sampling).")
    ap.add_argument("--workers", type=int, default=4, help="Concurrent samples in flight (default 4).")
    args = ap.parse_args()

    fields = args.models

    # Read input (tolerate a truncated/blank last line from a partial download).
    samples = []
    skipped = 0
    with open(args.input, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                samples.append(json.loads(line))
            except json.JSONDecodeError:
                skipped += 1
    if skipped:
        print(f"(skipped {skipped} malformed line(s) in input)")

    # Load any existing output up front so sampling can EXTEND it (not re-pick).
    existing = load_existing(args.output)

    # Reproducible sampling that PRESERVES already-generated rows.
    #   - fresh run (no existing): identical to a seeded random sample of size N.
    #   - scale-up (existing < N): keep ALL existing rows, add new seeded rows to reach N.
    # This makes --sample 1000 a SUPERSET of an earlier --sample 500 (no wasted work).
    if args.sample is not None and args.sample < len(samples):
        locked_ids = set(existing.keys())
        locked = [r for r in samples if r.get("hm_index") in locked_ids]
        # SAFETY: never drop already-generated rows. Effective target is at least
        # the number of existing rows, so the output file can only grow, never shrink.
        target = max(args.sample, len(locked))
        if target < len(locked):  # unreachable, but explicit
            target = len(locked)
        if len(locked) >= target:
            samples = locked  # keep ALL existing rows (do not truncate to args.sample)
            if args.sample < len(locked):
                print(f"NOTE: --sample {args.sample} < {len(locked)} existing rows; "
                      f"keeping all {len(locked)} (refusing to shrink the file).")
        else:
            pool = [r for r in samples if r.get("hm_index") not in locked_ids]
            rng = random.Random(args.seed)
            need = target - len(locked)
            extra = sorted(rng.sample(range(len(pool)), min(need, len(pool))))
            samples = locked + [pool[i] for i in extra]
    if args.limit is not None:
        samples = samples[: args.limit]
    order, rows, work = [], {}, []
    for s in samples:
        idx = s.get("hm_index")
        order.append(idx)
        base = existing.get(idx, {
            "hm_index": idx,
            "docstring": s.get("docstring"),
            "human_code": s.get("human_code"),
        })
        rows[idx] = base
        need = [fld for fld in fields if not _has(base, fld)]
        if need:
            work.append((s, idx, need))

    print(f"{len(samples)} samples | {len(samples) - len(work)} already complete for {fields} "
          f"| {len(work)} to generate | lang={args.lang} | workers={args.workers}")

    lock = threading.Lock()

    def write_all():
        tmp = args.output + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            for idx in order:
                f.write(json.dumps(rows[idx], ensure_ascii=False) + "\n")
        os.replace(tmp, args.output)  # atomic — never leaves a half-written file

    write_all()  # normalize/create the file up front

    if work:
        with ThreadPoolExecutor(max_workers=args.workers) as pool:
            futures = {pool.submit(process_one, s, rows[idx], need, args.lang): idx
                       for (s, idx, need) in work}
            for fut in tqdm(as_completed(futures), total=len(futures), desc=f"Generating ({args.lang})"):
                merged = fut.result()
                with lock:
                    rows[merged["hm_index"]] = merged
                    write_all()

    print(f"Done. Wrote {args.output}")


if __name__ == "__main__":
    main()
