#!/bin/bash
# One command to analyze every author column across both languages and print the
# comparison tables + conclusions. Needs NO API keys — all local tools.
#
#   bash run_all.sh                      # defects + complexity (fast, no network)
#   TOOLS=defects,complexity,security bash run_all.sh   # also run Semgrep (slow, needs network)
#
# Reads:  1_Datasets/{python,java}_dataset_NEWAI.jsonl  (from generation)
# Writes: 4_Results/<lang>/data/<author>.json            (machine-readable)
#         4_Results/<lang>/{defects,vulnerabilities,complexity}/  (readable, 6_Results-style)
#         4_Results/COMPARISON_<lang>.txt                 (comparison + significance)

cd "$(dirname "$0")" || exit 1
TOOLS="${TOOLS:-defects,complexity}"
echo "Tools: $TOOLS"

for lang in python java; do
  f="1_Datasets/${lang}_dataset_NEWAI.jsonl"
  if [ ! -s "$f" ]; then
    echo "skip $lang — $f not found yet"
    continue
  fi
  echo "============================================================"
  echo " ANALYZING $lang"
  echo "============================================================"
  python3 3_Analysis/analyze.py --input "$f" --lang "$lang" --tools "$TOOLS"
  python3 3_Analysis/compare.py --lang "$lang" | tee "4_Results/COMPARISON_${lang}.txt"
done

# Build the clean per-dimension report tree from the JSON data.
python3 3_Analysis/organize_results.py

echo
echo "Done. Comparison: 4_Results/COMPARISON_{python,java}.txt"
echo "Per-dimension reports: 4_Results/<lang>/{defects,vulnerabilities,complexity}/"
