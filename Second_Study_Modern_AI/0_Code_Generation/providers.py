"""
Provider clients for generating code from a task description (docstring).

Three providers, each exposing `generate(docstring, language) -> str` and returning
ONLY source code (markdown fences stripped). Credentials are read from the
environment by each SDK's default client:

    ANTHROPIC_API_KEY   -> Claude        (claude-opus-4-8)
    OPENAI_API_KEY      -> "Codex"       (gpt-5.5)
    GEMINI_API_KEY      -> Gemini Pro    (gemini-3.1-pro-preview)  (GOOGLE_API_KEY also works)

SDKs (see 0_Code_Generation/requirements_gen.txt):
    pip install anthropic openai google-genai
"""

import json
import os
import re
import time
import urllib.request

# Local (Ollama) model id — override with: export LOCAL_MODEL=qwen2.5-coder:7b
LOCAL_MODEL = os.environ.get("LOCAL_MODEL", "qwen2.5-coder:14b")
OLLAMA_HOST = os.environ.get("OLLAMA_HOST", "http://localhost:11434").rstrip("/")

# Active column name -> model id. Current setup: one paid frontier model (Claude),
# one Gemini Pro model, one free local open-weight model (Ollama).
MODELS = {
    "claude_code":     "claude-opus-4-8",
    "gemini_code":     "gemini-3.1-pro-preview",
    "gemini_pro_code": "gemini-3.1-pro-preview",
    "local_code":      LOCAL_MODEL,
}

_SYSTEM = (
    "You are an expert {lang} programmer. Given a task description, write a single, "
    "self-contained {lang} implementation that fulfills it. Output ONLY the raw {lang} "
    "source code: no explanations, no markdown code fences, no commentary, no example "
    "usage or tests unless the task explicitly requires them. If the task implies a "
    "function, write just that function."
)


def _strip_code_fences(text: str) -> str:
    """Return the body of the first ```fenced block, else the trimmed text."""
    if not text:
        return ""
    m = re.search(r"```[a-zA-Z0-9_+-]*\n(.*?)```", text, flags=re.DOTALL)
    if m:
        return m.group(1).strip()
    return text.strip()


def _retry(fn, attempts: int = 6, base: float = 3.0):
    """Call fn(), retrying transient errors with exponential backoff.

    6 attempts with base 3s → waits ~3,6,12,24,48s (capped) — rides out the free
    tier's transient 503 "high demand" responses.
    """
    last = None
    for i in range(attempts):
        try:
            return fn()
        except Exception as e:  # noqa: BLE001 - providers raise heterogeneous errors
            last = e
            if i == attempts - 1:
                break
            time.sleep(min(base * (2 ** i), 60))
    if last is not None:
        raise last
    raise RuntimeError("retry failed with no exception captured")


# --- Anthropic / Claude ----------------------------------------------------
_anthropic_client = None


def _claude(docstring: str, language: str) -> str:
    global _anthropic_client
    if _anthropic_client is None:
        import anthropic
        _anthropic_client = anthropic.Anthropic()

    def call():
        resp = _anthropic_client.messages.create(
            model=MODELS["claude_code"],
            max_tokens=8192,
            system=_SYSTEM.format(lang=language),
            messages=[{"role": "user", "content": docstring}],
        )
        return next((b.text for b in resp.content if b.type == "text"), "")

    return _strip_code_fences(_retry(call))


# --- OpenAI / "Codex" (gpt-5.5) -------------------------------------------
_openai_client = None


def _codex(docstring: str, language: str) -> str:
    global _openai_client
    if _openai_client is None:
        from openai import OpenAI
        _openai_client = OpenAI()

    def call():
        # Responses API handles the gpt-5.x reasoning models cleanly.
        resp = _openai_client.responses.create(
            model=MODELS["codex_code"],
            instructions=_SYSTEM.format(lang=language),
            input=docstring,
        )
        return resp.output_text or ""

    return _strip_code_fences(_retry(call))


# --- Google / Gemini -------------------------------------------------------
_gemini_client = None


def _gemini(docstring: str, language: str) -> str:
    global _gemini_client
    if _gemini_client is None:
        from google import genai
        _gemini_client = genai.Client()  # reads GEMINI_API_KEY / GOOGLE_API_KEY

    def call():
        from google.genai import types
        resp = _gemini_client.models.generate_content(
            model=MODELS["gemini_code"],
            contents=docstring,
            config=types.GenerateContentConfig(
                system_instruction=_SYSTEM.format(lang=language),
                max_output_tokens=4096,
                # Cap thinking to ~LOW level (~500 tokens) to keep cost reasonable.
                # Pro can't disable thinking fully (unlike Flash's thinking_budget=0).
                thinking_config=types.ThinkingConfig(thinking_budget=512),
            ),
        )
        text = resp.text or ""
        if not text.strip():
            # 200 OK but no text (MAX_TOKENS / SAFETY / RECITATION). Surface it so
            # _retry tries again and, if it never fills, it's logged as a failure
            # (empty cell) that a later resume pass can re-attempt.
            reason = None
            for c in (resp.candidates or []):
                reason = c.finish_reason
            raise RuntimeError(f"empty gemini response (finish_reason={reason})")
        return text

    return _strip_code_fences(_retry(call))


# --- Google / Gemini 3.1 Pro -----------------------------------------------
_gemini_pro_client = None


def _gemini_pro(docstring: str, language: str) -> str:
    global _gemini_pro_client
    if _gemini_pro_client is None:
        from google import genai
        _gemini_pro_client = genai.Client()  # reads GEMINI_API_KEY / GOOGLE_API_KEY

    def call():
        from google.genai import types
        resp = _gemini_pro_client.models.generate_content(
            model=MODELS["gemini_pro_code"],
            contents=docstring,
            config=types.GenerateContentConfig(
                system_instruction=_SYSTEM.format(lang=language),
                max_output_tokens=4096,
                # Cap thinking to ~LOW level (~500 tokens) to keep cost reasonable.
                # Pro can't disable thinking fully (unlike Flash's thinking_budget=0).
                thinking_config=types.ThinkingConfig(thinking_budget=512),
            ),
        )
        text = resp.text or ""
        if not text.strip():
            reason = None
            for c in (resp.candidates or []):
                reason = c.finish_reason
            raise RuntimeError(f"empty gemini-pro response (finish_reason={reason})")
        return text

    return _strip_code_fences(_retry(call))


# --- Local / Ollama (open-weight, free) ------------------------------------
def _local(docstring: str, language: str) -> str:
    """Generate via a locally-served Ollama model (no API key, no per-token cost)."""
    payload = {
        "model": LOCAL_MODEL,
        "messages": [
            {"role": "system", "content": _SYSTEM.format(lang=language)},
            {"role": "user", "content": docstring},
        ],
        "stream": False,
        "options": {"num_ctx": 8192},
    }

    def call():
        req = urllib.request.Request(
            f"{OLLAMA_HOST}/api/chat",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=900) as r:
            data = json.loads(r.read().decode("utf-8"))
        return data.get("message", {}).get("content", "")

    return _strip_code_fences(_retry(call))


# GENERATORS holds every implemented provider; only MODELS keys are active by default.
# `codex_code` (gpt-5.5) stays available if you want to re-enable the OpenAI column later.
GENERATORS = {
    "claude_code":     _claude,
    "codex_code":      _codex,
    "gemini_code":     _gemini,
    "gemini_pro_code": _gemini_pro,
    "local_code":      _local,
}


def generate(field: str, docstring: str, language: str) -> str:
    """Generate code for one provider column. Returns code string ("" on failure)."""
    return GENERATORS[field](docstring, language)
