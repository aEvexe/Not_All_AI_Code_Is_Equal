# 0. Code Generation — Claude / Codex / Gemini columns

The original study compared **Human** code against **ChatGPT / DeepSeek-Coder / Qwen-Coder**,
using a dataset where each row already contained those AI columns. This step regenerates the
AI columns with three current models so the same defect / vulnerability / complexity analyses
can be run on them:

| Output column | Model ID | Cost | Credential |
|---------------|----------|------|------------|
| `claude_code` | `claude-opus-4-8` | paid API | `ANTHROPIC_API_KEY` |
| `gemini_code` | `gemini-3.1-pro-preview` | paid API | `GEMINI_API_KEY` |
| `local_code`  | `qwen2.5-coder:14b` (Ollama) | free / local | none (Ollama running) |

> Mirrors the original study's economics: one paid frontier model + one free-tier API +
> one free local open-weight model. `gpt-5.5` ("codex_code") is still implemented and can be
> re-enabled with `--models ... codex_code` (needs `OPENAI_API_KEY`).

Each model is prompted with the sample's **`docstring`** (the same natural-language spec the
original AI columns were generated from) and asked for code only. `human_code` and `docstring`
are carried through unchanged, so the downstream Human baseline still works.

## Setup

```bash
pip install -r 0_Code_Generation/requirements_gen.txt   # anthropic google-genai tqdm (openai optional)
cp 0_Code_Generation/.env.example 0_Code_Generation/.env # then fill in the 2 keys
set -a; source 0_Code_Generation/.env; set +a

# Local model (no key): start Ollama and pull the coder model once
ollama serve &                       # if not already running
ollama pull qwen2.5-coder:14b        # ~9 GB; use :7b on tighter RAM
```

## Generate (validate on the 100-sample set first)

```bash
# Python
python 0_Code_Generation/generate_ai_code.py \
  --input  1_dataset_sample_100/python_dataset.jsonl \
  --output 1_dataset_sample_100/python_dataset_NEWAI.jsonl \
  --lang python

# Java
python 0_Code_Generation/generate_ai_code.py \
  --input  1_dataset_sample_100/java_dataset.jsonl \
  --output 1_dataset_sample_100/java_dataset_NEWAI.jsonl \
  --lang java
```

Useful flags: `--limit N` (first N samples), `--workers N` (concurrency, default 4),
`--models claude_code gemini_code` (subset of providers). The run is **resumable** — re-running
skips rows already complete in the output, so rate-limits / interruptions are safe.

When ready for the full study, point `--input` at the Zenodo `python_dataset.jsonl` /
`java_dataset.jsonl` (285k / 221k rows). Mind the API cost at that scale — start with `--limit`.

## Then run the analyses on the new columns

The analysis scripts select **one field at a time**; run each once per column
(`human_code`, `claude_code`, `gemini_code`, `local_code`) on the `_NEWAI` dataset.

- **Complexity** — already wired to the `_NEWAI` files and the new field list
  (`5_Code_Complexity_Analysis/complexity_stats_{python,java}.py`), so it loops all four columns in one run.
- **Defects (Python)** — set `INPUT_FILE` / `OUTPUT_FILE` / `CODE_TYPE_TO_ANALYZE` (= e.g. `claude_code`)
  and `ODC_MAPPING_XLSX = "2_ODC_Mapping/Mapping_Pylint_ODC.xlsx"` at the top of `pylint_ODC.py`,
  then `process_pylint_results.py` (enter the model name when prompted).
- **Defects (Java)** — set `input_path` / `output_dir` / `code_field` in `wrap_java_functions.py`,
  run `run_PMD_analysis.sh`, then `process_PMD_results.py` (set `ODC_MAPPING_FILE` and `total_size`).
- **Security** — set the extracted key in `run_semgrep_python.py` (`item.get('claude_code')`) /
  pass the field for Java, then the matching `process_semgrep_results_*.py`.

> Naming note: the OpenAI column is called `codex_code` for parity with the study's "one column per
> model" convention, but it is produced by `gpt-5.5`. Record this in any write-up.
