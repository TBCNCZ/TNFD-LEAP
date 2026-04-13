# Module 01 — ENCORE Screening

## Purpose
This module is the entry point for the nature risk assessment pipeline. It takes the analyst's
portfolio CSV, validates or assigns ISIC codes to each entity using Claude, writes a
colour-coded Excel review file for analyst sign-off, then runs the full ENCORE dependency
and pressure rating mapping on the approved codes.

## Inputs
- `data/input/portfolio.csv` — analyst's portfolio (see CONTEXT.md for schema)
- `data/encore/06. Dependency mat ratings.csv` — ENCORE dependency ratings
- `data/encore/07. Pressure mat ratings.csv` — ENCORE pressure ratings
- `data/reference/isic_rev4_full.csv` — full ISIC Rev.4 classification list

## Outputs
- `output/{run_id}/review_for_approval.xlsx` — analyst review file (see CONTEXT.md for tab spec)
- `output/{run_id}/01_ENCORE_output.xlsx` — final heatmap output
- Updates `state/pipeline_state.json` with approved ISIC codes, dependency scores,
  pressure scores, and per-entity rating vectors

## Entry point
`modules/01_encore/encore_screening.py`
Called by `run_pipeline.py` — do not add command-line argument handling.

---

## Workflow — follow this sequence exactly

### Sub-step 1: ISIC code mapping

1. Load and validate `portfolio.csv` using `utils/validators.py`
2. Load ENCORE CSVs using `utils/encore_loader.py` → extract deduplicated ISIC reference list
3. Generate Claude prompt using `prompts.py` → `ISIC_MAPPING_PROMPT` template
   - Inject full ENCORE ISIC reference list as compact pipe-delimited table: `code|section|division|group|class`
   - Inject all portfolio entities as a JSON array
   - Prompt instructs Claude to return a JSON array — one object per entity
   - Batch into groups of 20 if portfolio has >20 entities
4. Write prompt to `output/{run_id}/prompts/01_isic_mapping_prompt.txt`
5. Call `utils/claude_client.py` → `get_claude_response()` (handles manual/API mode)
6. Validate response JSON using `utils/claude_client.py` → `validate_response()`
7. Write `output/{run_id}/review_for_approval.xlsx` (see CONTEXT.md for tab spec)
8. **Analyst checkpoint:**
   ```
   ──────────────────────────────────────────────────────
   ACTION NEEDED — ISIC code review required
   ──────────────────────────────────────────────────────
   Please review: output/{run_id}/review_for_approval.xlsx
   
   - Check the "Suggested ISIC Code" column for each entity
   - Edit the "Final ISIC Code" column where needed
   - Do not change any other columns
   - Save the file when done
   
   Press Enter when ready to continue...
   ──────────────────────────────────────────────────────
   ```
9. Read back analyst's "Final ISIC Code" column from saved file
10. Write approved ISIC codes to pipeline state

### Sub-step 2: ENCORE rating mapping

1. Load approved ISIC codes from pipeline state
2. Match each code to ENCORE dependency and pressure rating CSVs using `utils/encore_loader.py`
3. Score each entity across all dependency and pressure dimensions
4. Write `output/{run_id}/01_ENCORE_output.xlsx` (see CONTEXT.md for tab spec)
5. Write dependency scores, pressure scores and rating vectors to pipeline state
6. Mark module complete in pipeline state

---

## Key rules

- All prompt strings must be in `prompts.py` — none inline in `encore_screening.py`
- All Excel styling must use `utils/excel_helpers.py` — no local style definitions
- All state operations must use `utils/state_manager.py` — no direct JSON manipulation
- All Claude interactions must use `utils/claude_client.py` — no direct `anthropic` imports
- All file paths must use `pathlib.Path` — no hardcoded strings
- Never overwrite `review_for_approval.xlsx` if analyst has already filled in the
  "Final ISIC Code" column — check for existing data and warn before overwriting:
  ```
  WARNING: review_for_approval.xlsx already contains analyst input.
  Overwriting will lose your previous review.
  Type YES to overwrite, or press Enter to skip: 
  ```
- Log each entity's mapping result to console as it is processed:
  ```
  [01/50] Supplier A → ISIC 0111 (High confidence) ✓
  [02/50] Site B → ISIC 0710 (Medium confidence) ⚠ flagged for review
  ```
- Unmatched entities after approval: log warning, mark "UNMATCHED" in output, do not crash
- API errors after retries: write "API_ERROR" to Suggested ISIC Code cell, flag red, continue

---

## Error handling

| Situation | Behaviour |
|-----------|-----------|
| Missing required columns in portfolio.csv | Raise `ValueError` — plain English message listing missing columns and expected schema |
| Claude returns malformed JSON | Prompt analyst to retry — max 3 attempts; write "PARSE_ERROR" to state after 3 failures |
| ISIC code in approved file not found in ENCORE | Attempt prefix match (4→3→2→1 digits); if still no match, mark "UNMATCHED" and log warning |
| ENCORE CSV not found | Raise `FileNotFoundError` with plain English message and expected file path |
| Analyst closes review file without filling Final ISIC Code | Detect empty column on read-back; prompt analyst to complete before continuing |

---

## Testing

Before running on real portfolio data, verify all code paths using
`modules/01_encore/tests/portfolio_sample.csv` which must contain exactly these 5 cases:

| Case | Setup |
|------|-------|
| 1 | Entity with correct existing ISIC code |
| 2 | Entity with wrong existing ISIC code |
| 3 | Entity with no code — well-known company (Claude should identify confidently) |
| 4 | Entity with no code — ambiguous description (should trigger Low confidence + flag) |
| 5 | Multi-activity entity (should trigger flag noting which activity was used) |

All 5 cases must produce expected output before the module is considered complete.
