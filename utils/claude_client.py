"""
Claude client for the Nature Risk Assessment Pipeline — manual (file-based) mode.

The pipeline writes a self-contained prompt file and a blank response file.
The analyst pastes the prompt into Claude chat, copies the response, pastes it
into the response file, saves it, and presses Enter. The pipeline then reads,
validates, and continues.

No API key is needed. No programmatic calls are made to any Claude endpoint.

All Claude interactions in module code must call get_claude_response() from
this module. Never import anthropic directly in module code.

# ── API MODE PLACEHOLDER ───────────────────────────────────────────────────────
# To add programmatic API calls back later:
#   1. Add CLAUDE_MODE and CLAUDE_API_ROUTE settings to .env.example and .env
#   2. Read those settings from the environment at import time (os.getenv)
#   3. Add an _api_response(prompt, schema) function that handles:
#        - Client instantiation (anthropic.Anthropic / boto3 / AnthropicVertex)
#        - HTTP call with model, max_tokens, messages
#        - Retry loop with exponential backoff (1s / 2s / 4s, max 3 attempts)
#        - Rate-limit courtesy delay (1s between successful calls)
#        - web_search tool injection if use_web_search=True
#   4. In get_claude_response(), check CLAUDE_MODE and route to _api_response()
#      before falling through to _manual_response()
#   The prompt string and response schema are already fully assembled at the
#   call site — only the transport layer needs adding.
#   See CLAUDE.md §Shared utilities for the original dual-mode design spec.
# ──────────────────────────────────────────────────────────────────────────────
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

load_dotenv()

# ── Configuration ─────────────────────────────────────────────────────────────

OUTPUT_DIR   = Path(os.getenv("OUTPUT_DIR", "output"))
_MAX_RETRIES = 3


# ── Prompt assembly ───────────────────────────────────────────────────────────

def generate_prompt(module_id: str, template: str, context: dict[str, Any]) -> str:
    """
    Assemble a final prompt string from a template and runtime context data.

    Template placeholders use Python's str.format() syntax: {key}.
    All keys must be present in context.

    Args:
        module_id: Module identifier (e.g. "01") — used in error messages only.
        template: Prompt template string containing {placeholder} variables.
        context: Dict mapping placeholder names to their runtime values.

    Returns:
        Fully assembled prompt string ready to be written to the prompt file.

    Raises:
        ValueError: If the template references a placeholder not found in context.
    """
    try:
        return template.format(**context)
    except KeyError as e:
        raise ValueError(
            f"Module {module_id} prompt template uses a placeholder {e} that "
            f"was not found in the context dict.\n"
            f"Available keys: {sorted(context.keys())}\n"
            f"Check the prompts.py template for module {module_id}."
        )


# ── Response validation ───────────────────────────────────────────────────────

def validate_response(
    response_text: str,
    schema: dict[str, type],
) -> tuple[bool, list[dict] | dict | None, str]:
    """
    Parse and validate a Claude response against an expected JSON schema.

    Accepts responses that are either a single JSON object or a JSON array of
    objects. Each object is checked for the required keys and their types.

    Markdown code fences (``` ```) are stripped before parsing so the analyst
    does not need to manually remove them from the response file.

    Args:
        response_text: Raw text from the response file (may include code fences).
        schema: Dict mapping required field names → expected Python types.
                Example: {"entity_name": str, "confidence": str, "flag_for_review": bool}

    Returns:
        Tuple of (is_valid, parsed_data, error_message).
          is_valid    — True if parsing and all validation checks passed.
          parsed_data — Parsed list or dict, or None on failure.
          error_message — Empty string when is_valid is True; plain-English
                          explanation when False.
    """
    text = _strip_code_fences(response_text.strip())

    try:
        parsed = json.loads(text)
    except json.JSONDecodeError as e:
        return False, None, (
            f"Claude's response could not be read as JSON.\n"
            f"Error: {e}\n"
            f"First 500 characters of the response file:\n{response_text[:500]}\n\n"
            f"Make sure you copied Claude's complete response, including the opening "
            f"[ bracket and closing ] bracket."
        )

    # Normalise to list for uniform item-level validation
    items = parsed if isinstance(parsed, list) else [parsed]

    errors: list[str] = []
    for i, item in enumerate(items):
        if not isinstance(item, dict):
            errors.append(f"  Item {i + 1}: expected a JSON object, got {type(item).__name__}.")
            continue
        for field, expected_type in schema.items():
            if field not in item:
                errors.append(f"  Item {i + 1}: missing required field '{field}'.")
            elif not isinstance(item[field], expected_type):
                actual = type(item[field]).__name__
                errors.append(
                    f"  Item {i + 1}: field '{field}' should be {expected_type.__name__} "
                    f"but got {actual}."
                )

    if errors:
        return False, None, (
            f"Claude's response has {len(errors)} validation issue(s):\n"
            + "\n".join(errors)
            + "\n\nPlease update the response file with Claude's complete JSON response "
            f"and try again."
        )

    return True, parsed, ""


# ── Main entry point ──────────────────────────────────────────────────────────

def get_claude_response(
    prompt: str,
    module_id: str,
    prompt_filename: str,
    schema: dict[str, type],
    run_output_dir: Path | None = None,
) -> tuple[bool, list[dict] | dict | None, str]:
    """
    Run the manual Claude workflow: write prompt file, write blank response file,
    instruct analyst to fill it, then read and validate the response.

    Prompt is written to:  output/{run}/prompts/{prompt_filename}.txt
    Response is read from: output/{run}/responses/{prompt_filename}_response.txt

    # ── API MODE PLACEHOLDER ──────────────────────────────────────────────────
    # To route to programmatic API calls instead of the manual workflow, add a
    # CLAUDE_MODE check here before the _manual_response() call, e.g.:
    #
    #   if CLAUDE_MODE == "api":
    #       return _api_response(prompt, schema)
    #
    # See the module docstring for what _api_response() needs to implement.
    # ─────────────────────────────────────────────────────────────────────────

    Args:
        prompt: Fully assembled prompt string (build with generate_prompt() first).
        module_id: Module identifier (e.g. "01") — used for logging only.
        prompt_filename: Stem for the prompt and response files, without extension
                         (e.g. "01_isic_mapping_prompt"). The response file will be
                         named "{prompt_filename}_response.txt".
        schema: JSON validation schema dict passed to validate_response().
        run_output_dir: Path to the current run's output folder. Defaults to
                        OUTPUT_DIR / "latest" if not provided.

    Returns:
        Tuple of (success, parsed_data, error_message).
          success     — True if a valid response was obtained.
          parsed_data — Parsed JSON (list or dict) on success, None on failure.
          error_message — Empty on success; plain-English explanation on failure.
    """
    out_dir       = run_output_dir or (OUTPUT_DIR / "latest")
    prompts_dir   = out_dir / "prompts"
    responses_dir = out_dir / "responses"
    prompts_dir.mkdir(parents=True, exist_ok=True)
    responses_dir.mkdir(parents=True, exist_ok=True)

    prompt_path   = prompts_dir   / f"{prompt_filename}.txt"
    response_path = responses_dir / f"{prompt_filename}_response.txt"

    prompt_path.write_text(prompt, encoding="utf-8")

    return _manual_response(prompt_path, response_path, schema)


# ── Manual (file-based) mode ──────────────────────────────────────────────────

def _manual_response(
    prompt_path: Path,
    response_path: Path,
    schema: dict[str, type],
) -> tuple[bool, list[dict] | dict | None, str]:
    """
    File-based manual workflow.

    Writes a blank response file with a placeholder comment, instructs the
    analyst to paste Claude's response into it and save, then reads and
    validates. Retries up to _MAX_RETRIES times on validation failure.

    Args:
        prompt_path: Path to the already-written prompt file.
        response_path: Path where the analyst should save Claude's response.
        schema: JSON validation schema for validate_response().

    Returns:
        Tuple of (success, parsed_data, error_message).
    """
    # Write a placeholder so the analyst can open the file straight away
    response_path.write_text(
        "# Paste Claude's complete JSON response below this line.\n"
        "# Delete this comment line first, then save the file.\n",
        encoding="utf-8",
    )

    print("\n" + "─" * 60)
    print("ACTION NEEDED — Claude input required")
    print("─" * 60)
    print(f"1. Open the PROMPT file and copy its full contents:")
    print(f"   {prompt_path}")
    print()
    print(f"2. Paste into Claude at claude.ai (or Claude Enterprise)")
    print()
    print(f"3. Copy Claude's full response, then open the RESPONSE file:")
    print(f"   {response_path}")
    print(f"   Paste Claude's response into that file (replacing the")
    print(f"   comment lines at the top) and save it.")
    print()
    print(f"4. Press Enter here when the file is saved.")
    print("─" * 60 + "\n")

    for attempt in range(1, _MAX_RETRIES + 1):
        if attempt > 1:
            print(f"\nAttempt {attempt} of {_MAX_RETRIES}.")
            print("Update the response file with Claude's corrected response,")
            print("save it, then press Enter again.")

        input("Press Enter when you have saved Claude's response to the file... ")

        if not response_path.exists():
            print(f"\nResponse file not found at:\n  {response_path}")
            print("Please save the file at that path and try again.")
            continue

        raw = response_path.read_text(encoding="utf-8")
        # Strip the placeholder comment lines so they don't break JSON parsing
        response_text = "\n".join(
            ln for ln in raw.splitlines() if not ln.strip().startswith("#")
        ).strip()

        if not response_text:
            print(
                "\nThe response file is empty or still contains only the placeholder comment.\n"
                "Please paste Claude's JSON response into the file and try again."
            )
            continue

        is_valid, parsed, error = validate_response(response_text, schema)
        if is_valid:
            return True, parsed, ""

        print(f"\nThe response could not be validated. Details:\n{error}")
        if attempt < _MAX_RETRIES:
            print(
                "\nPlease check that Claude's complete JSON response is in the file "
                "(including the opening [ bracket and closing ] bracket), save it, "
                "then press Enter to try again."
            )
        else:
            print(
                f"\nMaximum attempts ({_MAX_RETRIES}) reached without a valid response.\n"
                f"This entry will be flagged for manual review in the output file."
            )
            return False, None, error

    return False, None, "Maximum attempts reached without a valid response."


# ── Internal helpers ──────────────────────────────────────────────────────────

def _strip_code_fences(text: str) -> str:
    """
    Remove markdown code fences from a string so json.loads() can parse it.

    Handles both ``` and ```json fence openings. Safe to call when no fences
    are present — returns the string unchanged.
    """
    if not text.startswith("```"):
        return text
    lines = text.splitlines()
    inner = [ln for ln in lines if not ln.strip().startswith("```")]
    return "\n".join(inner).strip()
