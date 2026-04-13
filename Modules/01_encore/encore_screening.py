"""
Module 01 — ENCORE Screening.

Entry point: run(run_output_dir). Called by run_pipeline.py — no command-line
argument handling here.

Two sub-steps:
  1. ISIC code mapping  — Claude suggests/validates ISIC codes; analyst reviews
  2. ENCORE rating mapping — approved codes matched to dependency & pressure ratings
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font

# ── Import prompts from the same directory ────────────────────────────────────
# Module directory names starting with a digit can't be imported the normal way;
# temporarily add the module directory to sys.path.
_MODULE_DIR = Path(__file__).parent
sys.path.insert(0, str(_MODULE_DIR))
from prompts import ISIC_MAPPING_EXAMPLE, ISIC_MAPPING_PROMPT, ISIC_MAPPING_SCHEMA
sys.path.pop(0)

# ── Utility imports ───────────────────────────────────────────────────────────
import utils.excel_helpers as eh
from utils.claude_client import generate_prompt, get_claude_response
from utils.encore_loader import (
    compute_numeric_score,
    format_isic_reference_for_prompt,
    get_isic_metadata,
    get_isic_reference_list,
    get_rating_columns,
    get_top_dimension,
    load_dependency_ratings,
    load_pressure_ratings,
    match_isic,
    parse_encore_code,
)
from utils.state_manager import (
    initialise_state,
    load_state,
    log_data_gap,
    mark_module_complete,
    update_entity_bulk,
)
from utils.validators import (
    validate_isic_code,
    validate_portfolio_columns,
    validate_portfolio_rows,
)

# ── Path constants ────────────────────────────────────────────────────────────
_DATA_DIR       = Path("data")
_PORTFOLIO_PATH = _DATA_DIR / "input" / "portfolio.csv"
_ENCORE_DIR     = _DATA_DIR / "encore"

_BATCH_SIZE       = 20   # max sector labels per Claude prompt
_REVIEW_FILENAME  = "review_for_approval.xlsx"
_OUTPUT_FILENAME  = "01_ENCORE_output.xlsx"

# ── Phase normalisation ───────────────────────────────────────────────────────
# Recognised Notes values that indicate an entity is in the construction phase.
_CONSTRUCTION_PHRASES: set[str] = {"under construction", "construction", "in construction"}

# Default ISIC code applied to all construction-phase entities.
# ENCORE Group 410 = Construction of buildings (covers residential, commercial, mixed-use).
# Analyst can override in the review file for specialist types:
#   421 = roads/railways, 422 = utility projects, 429 = other civil engineering,
#   432 = installations, 433 = finishing works, 439 = other specialist construction.
_CONSTRUCTION_ISIC = "410"
_CONSTRUCTION_REASONING = (
    "Entity is in the construction phase — ISIC 410 (Construction of buildings) applied. "
    "Review if a specialist construction sub-type is more appropriate: "
    "421 (roads/railways), 422 (utility projects), 429 (other civil engineering), "
    "432 (installations), 433 (finishing works), 439 (other specialist)."
)


def _normalise_phase(notes_value: str) -> str:
    """Return 'Under Construction' or 'Operational' from a raw Notes field value."""
    return (
        "Under Construction"
        if str(notes_value).strip().lower() in _CONSTRUCTION_PHRASES
        else "Operational"
    )


# ── Review file tab: "ISIC Mapping Review" ────────────────────────────────────
# One row per unique (Industry/Sector Label, Phase) combination.
_REVIEW_HEADERS = [
    "Industry/Sector Label",     # 1
    "Phase",                     # 2  — "Operational" | "Under Construction"
    "Entity Count",              # 3
    "Representative Description",# 4
    "Source",                    # 5  — "Existing Code" | "Construction Phase" | "Claude Suggestion" | "No Code / Error"
    "Existing ENCORE Code",      # 6  — raw portfolio value (shown for reference; not used for construction phase)
    "Derived ISIC Code",         # 7
    "ISIC Section",              # 8
    "ISIC Division",             # 9
    "ISIC Group",                # 10
    "ISIC Class Description",    # 11
    "ISIC Level",                # 12
    "Confidence",                # 13
    "Reasoning",                 # 14
    "Alternative Code",          # 15
    "Alternative Label",         # 16
    "Final ISIC Code",           # 17 — EDITABLE by analyst
    "Analyst Notes",             # 18
]

# Column index (1-based) of "Final ISIC Code" in the review tab
_FINAL_CODE_COL = 17

# Metadata columns in heatmap tabs (entity info before rating dimensions start)
_HEATMAP_META_HEADERS = [
    "Entity Name", "Type", "ISIC Code", "Country", "Notes", "ENCORE Match",
]


# ── Entry point ───────────────────────────────────────────────────────────────

def run(run_output_dir: Path) -> None:
    """
    Module 01 entry point — called by run_pipeline.py.

    Args:
        run_output_dir: Timestamped output directory for this run,
                        already created by run_pipeline.py.
    """
    print("\n" + "=" * 60)
    print("MODULE 01 — ENCORE Screening")
    print("=" * 60)

    _run_isic_mapping(run_output_dir)
    _run_encore_ratings(run_output_dir)

    print("\nModule 01 complete.")
    print(f"  Output: {run_output_dir / _OUTPUT_FILENAME}")


# ── Sub-step 1: ISIC code mapping ─────────────────────────────────────────────

def _run_isic_mapping(run_output_dir: Path) -> None:
    """
    Load portfolio, resolve ISIC codes, write sector-level review file,
    run analyst checkpoint, map approved codes back to all entities, write to state.

    Logic:
    - Entities with an existing ENCORE unique code or plain ISIC code in the
      portfolio are enriched directly from the ENCORE data (no Claude needed).
    - Entities without a code are deduplicated to their unique Industry/Sector
      Label. Claude Chat is asked to suggest a code for each unique label.
    - The review file has one row per unique sector label — far more manageable
      than one row per entity for large portfolios.
    - After analyst sign-off the approved code is mapped back to all entities
      sharing that label.
    """
    print("\n── Sub-step 1: ISIC code mapping ──────────────────────────────")

    # 1. Load and validate portfolio
    if not _PORTFOLIO_PATH.exists():
        raise FileNotFoundError(
            f"Portfolio file not found.\n"
            f"Expected at: {_PORTFOLIO_PATH}\n"
            f"Please place your portfolio.csv in the data/input/ folder."
        )
    print(f"\nLoading portfolio: {_PORTFOLIO_PATH}")
    df = pd.read_csv(_PORTFOLIO_PATH, dtype=str, encoding="latin-1").fillna("")

    validate_portfolio_columns(df)
    warnings = validate_portfolio_rows(df)
    if warnings:
        _MAX_WARN = 10
        print(f"\n  {len(warnings)} data quality warning(s):")
        for w in warnings[:_MAX_WARN]:
            print(w)
        if len(warnings) > _MAX_WARN:
            print(f"  ... and {len(warnings) - _MAX_WARN} more (suppressed)")
    print(f"\n  {len(df)} entities loaded.")

    # 2. Load ENCORE data — needed for both parsing existing codes and later ratings
    print("\nLoading ENCORE reference data ...")
    df_dep       = load_dependency_ratings(_ENCORE_DIR)
    ref_df       = get_isic_reference_list(df_dep)
    isic_ref_str = format_isic_reference_for_prompt(ref_df)
    print(f"  {len(ref_df)} ISIC codes in ENCORE reference list.")

    # 3. Parse existing codes and enrich with ISIC metadata from ENCORE.
    #    Result: dict mapping (sector_label, phase) → sector_row.
    #    Construction-phase rows are auto-coded; operational rows use existing logic.
    sector_table  = _build_sector_table(df, df_dep)
    n_existing    = sum(1 for s in sector_table.values() if s["source"] == "Existing Code")
    n_construct   = sum(1 for s in sector_table.values() if s["source"] == "Construction Phase")
    n_unknown     = sum(1 for s in sector_table.values() if s["source"] not in ("Existing Code", "Construction Phase"))
    print(
        f"\n  {len(sector_table)} unique (label, phase) combinations: "
        f"{n_existing} operational with existing codes, "
        f"{n_construct} construction phase (auto-coded to ISIC 410), "
        f"{n_unknown} needing Claude suggestions."
    )

    review_path = run_output_dir / _REVIEW_FILENAME

    # 4. Overwrite check
    if _review_has_analyst_edits(review_path):
        print(f"\nExisting review file found with analyst input:\n  {review_path}")
        answer = input(
            "\nWARNING: Overwriting will lose your previous review.\n"
            "Type YES to overwrite and re-run Claude, or press Enter to skip to the checkpoint: "
        ).strip()
        if answer.upper() != "YES":
            print("\nSkipping Claude step — proceeding directly to analyst checkpoint.")
            _analyst_checkpoint(run_output_dir, review_path, df)
            return

    # 5. Get Claude suggestions for operational labels that have no existing code.
    #    Construction-phase rows are auto-coded — never sent to Claude.
    unknown_labels = [
        key for key, s in sector_table.items()
        if s["source"] not in ("Existing Code", "Construction Phase")
    ]
    if unknown_labels:
        # unknown_labels is a list of (label, phase) tuples — extract just labels for prompt
        unknown_label_strs = [key[0] for key in unknown_labels]
        label_dicts = _build_label_dicts(df, unknown_label_strs)
        suggestions = _get_isic_suggestions_by_label(
            label_dicts, isic_ref_str, run_output_dir
        )
        # Merge Claude suggestions back into sector_table (keyed by (label, "Operational"))
        for sugg in suggestions:
            lbl = sugg.get("sector_label", "")
            key = (lbl, "Operational")
            if key in sector_table:
                meta = get_isic_metadata(sugg.get("suggested_isic_code", ""), df_dep)
                sector_table[key].update({
                    "derived_isic_code":  meta["isic_code"] or sugg.get("suggested_isic_code", ""),
                    "isic_section":       meta["isic_section"],
                    "isic_division":      meta["isic_division"],
                    "isic_group":         meta["isic_group"],
                    "isic_class_desc":    meta["isic_class_desc"],
                    "isic_level":         meta["isic_level"],
                    "confidence":         sugg.get("confidence", "Low"),
                    "reasoning":          sugg.get("reasoning", ""),
                    "alternative_code":   sugg.get("alternative_code", ""),
                    "alternative_label":  sugg.get("alternative_label", ""),
                })

    # 6. Log results
    _log_sector_results(sector_table)

    # 7. Write review file
    print(f"\nWriting review file: {review_path}")
    _write_review_file(review_path, sector_table)
    print("  Done.")

    # 8. Analyst checkpoint
    _analyst_checkpoint(run_output_dir, review_path, df)


def _review_has_analyst_edits(review_path: Path) -> bool:
    """Return True if the review file exists and Final ISIC Code column has any content."""
    if not review_path.exists():
        return False
    try:
        wb = load_workbook(review_path, data_only=True)
        if "ISIC Mapping Review" not in wb.sheetnames:
            return False
        ws = wb["ISIC Mapping Review"]
        for row in ws.iter_rows(
            min_row=2, min_col=_FINAL_CODE_COL, max_col=_FINAL_CODE_COL
        ):
            if any(cell.value and str(cell.value).strip() for cell in row):
                return True
        return False
    except Exception:
        return False

def _validate_and_normalize_isic(raw_code: str, dep_df: pd.DataFrame) -> tuple[str, bool]:
    """
    Validate and normalize an ISIC code against ENCORE reference data.
    
    Returns (normalized_code, is_valid) where normalized_code is the code as it
    appears in the ENCORE data, or empty string if invalid.
    
    Handles three input formats:
      - ENCORE unique code: "N_81_813_8130" → validates to "8130"
      - Short ENCORE code: "A_3_32" → validates to "032"
      - Plain ISIC code: "0141" → validates as-is
    """
    if not raw_code or not str(raw_code).strip():
        return "", False
    
    # Parse the code (handles ENCORE unique codes and plain ISIC codes)
    parsed_code = parse_encore_code(raw_code)
    if not parsed_code:
        return "", False
    
    # Try to find the code in ENCORE data
    match_row = match_isic(parsed_code, dep_df)
    if match_row is None:
        # Code not found even with prefix fallback
        return "", False
    
    # Return the code as it appears in ENCORE (normalized)
    normalized = str(match_row.get('_isic_code', '')).strip()
    return normalized, True


def _build_sector_table(
    df: pd.DataFrame, dep_df: pd.DataFrame
) -> dict[tuple[str, str], dict]:
    """
    Build one entry per unique (Industry/Sector Label, Phase) combination.

    Phase is derived from the Notes column ("Under Construction" or "Operational").
    Construction-phase rows are auto-coded to ISIC 410 and flagged for review.
    Operational rows use existing ENCORE codes where available; remainder go to Claude.

    Returns a dict keyed by (sector_label, phase) tuples.
    """
    table: dict[tuple[str, str], dict] = {}

    # Add normalised phase column for grouping
    df = df.copy()
    df["_phase"] = df.get("Notes", pd.Series(dtype=str)).fillna("").apply(_normalise_phase)

    for (label, phase), group in df.groupby(
        ["Industry/Sector Label", "_phase"], sort=True
    ):
        label = str(label).strip()
        count = len(group)

        # Most common existing ENCORE/ISIC code for this group (may be blank)
        existing_raw = (
            group["Existing ISIC Code"].value_counts().index[0]
            if "Existing ISIC Code" in group.columns and group["Existing ISIC Code"].any()
            else ""
        )
        existing_raw = str(existing_raw).strip()

        # Most common representative description
        rep_desc = (
            group["Description of Activity"].value_counts().index[0]
            if "Description of Activity" in group.columns
            else ""
        )

        if phase == "Under Construction":
            # Auto-code to construction ISIC regardless of any existing operational code.
            # Existing code is shown in review for reference only.
            meta   = get_isic_metadata(_CONSTRUCTION_ISIC, dep_df)
            source = "Construction Phase"
            conf   = "Auto"
            code   = _CONSTRUCTION_ISIC
            reason = _CONSTRUCTION_REASONING
        else:
    # ──── UPDATED: Validate existing code against ENCORE reference ────
            if existing_raw:
                norm_code, is_valid = _validate_and_normalize_isic(existing_raw, dep_df)
                if is_valid:
                    # Code found and validated in ENCORE
                    meta   = get_isic_metadata(norm_code, dep_df)
                    source = "Existing Code"
                    conf   = "Auto"
                    code   = norm_code
                    reason = ""
                else:
                    # Code provided but NOT found in ENCORE — error condition
                    meta   = {k: "" for k in
                            ("isic_code","isic_section","isic_division",
                            "isic_group","isic_class_desc","isic_level")}
                    source = "No Code / Error"
                    conf   = ""
                    code   = ""
                    reason = f"Existing code '{existing_raw}' does not match any ENCORE ISIC code. Manual review required."
            else:
                # No existing code — needs Claude suggestion
                meta   = {k: "" for k in
                        ("isic_code","isic_section","isic_division",
                        "isic_group","isic_class_desc","isic_level")}
                source = "Claude Suggestion"
                conf   = ""
                code   = ""
                reason = ""

        table[(label, phase)] = {
            "sector_label":      label,
            "phase":             phase,
            "entity_count":      count,
            "rep_description":   str(rep_desc).strip(),
            "source":            source,
            "existing_raw":      existing_raw,
            "derived_isic_code": code,
            "isic_section":      meta["isic_section"],
            "isic_division":     meta["isic_division"],
            "isic_group":        meta["isic_group"],
            "isic_class_desc":   meta["isic_class_desc"],
            "isic_level":        meta["isic_level"],
            "confidence":        conf,
            "reasoning":         reason,
            "alternative_code":  "",
            "alternative_label": "",
        }

    return table


def _build_label_dicts(df: pd.DataFrame, labels: list[str]) -> list[dict]:
    """
    Build the list of label objects to pass to Claude.

    Each object contains the sector label and a representative description
    drawn from the portfolio to give Claude useful context.
    """
    result = []
    for label in labels:
        group = df[df["Industry/Sector Label"] == label]
        rep_desc = (
            group["Description of Activity"].value_counts().index[0]
            if not group.empty and "Description of Activity" in group.columns
            else ""
        )
        result.append({
            "sector_label": label,
            "representative_description": str(rep_desc).strip(),
        })
    return result


def _get_isic_suggestions_by_label(
    label_dicts: list[dict],
    isic_ref_str: str,
    run_output_dir: Path,
) -> list[dict]:
    """
    Call Claude Chat for ISIC suggestions for sector labels without codes.

    Batches if >_BATCH_SIZE labels. Returns flat list of result dicts.
    Labels in a failed batch receive error-placeholder results.
    """
    results: list[dict] = []
    batches   = [label_dicts[i : i + _BATCH_SIZE] for i in range(0, len(label_dicts), _BATCH_SIZE)]
    n_batches = len(batches)

    for b_num, batch in enumerate(batches, start=1):
        start_idx = (b_num - 1) * _BATCH_SIZE + 1
        end_idx   = min(b_num * _BATCH_SIZE, len(label_dicts))

        batch_info = (
            f"BATCH {b_num} OF {n_batches} — Labels {start_idx}–{end_idx} of "
            f"{len(label_dicts)}. Process ONLY these {len(batch)} sector labels."
            if n_batches > 1
            else f"Processing all {len(label_dicts)} sector labels."
        )

        prompt = generate_prompt(
            "01",
            ISIC_MAPPING_PROMPT,
            {
                "batch_info":       batch_info,
                "isic_reference":   isic_ref_str,
                "labels_json":      json.dumps(batch, indent=2, ensure_ascii=False),
                "example_response": ISIC_MAPPING_EXAMPLE,
            },
        )

        stem = (
            f"01_isic_mapping_prompt_batch{b_num}" if n_batches > 1
            else "01_isic_mapping_prompt"
        )

        print(f"\n  Batch {b_num}/{n_batches} ({len(batch)} sector labels)")

        success, parsed, error = get_claude_response(
            prompt=prompt,
            module_id="01",
            prompt_filename=stem,
            schema=ISIC_MAPPING_SCHEMA,
            run_output_dir=run_output_dir,
        )

        if success and isinstance(parsed, list):
            results.extend(parsed)
        else:
            print(f"\n  WARNING: Batch {b_num} failed. Error:\n  {error}")
            results.extend(_error_placeholder_label(e["sector_label"]) for e in batch)

    return results


def _error_placeholder_label(sector_label: str) -> dict:
    """Placeholder result for a sector label whose Claude response could not be parsed."""
    return {
        "sector_label":       sector_label,
        "suggested_isic_code":  "PARSE_ERROR",
        "suggested_isic_label": "Could not retrieve — manual review required",
        "confidence":           "Low",
        "reasoning":            "Claude response could not be parsed after 3 attempts.",
        "alternative_code":     "",
        "alternative_label":    "",
    }


def _log_sector_results(sector_table: dict[tuple[str, str], dict]) -> None:
    """Print a one-line summary per (sector label, phase) combination."""
    print()
    total = len(sector_table)
    for i, ((label, phase), s) in enumerate(sector_table.items(), start=1):
        code   = s.get("derived_isic_code", "?") or "?"
        conf   = s.get("confidence", "?")
        src    = s.get("source", "?")
        short  = label[:38]
        ph_tag = "[UC]" if phase == "Under Construction" else "    "
        is_err = code in ("API_ERROR", "PARSE_ERROR", "?")
        marker = "✗ ERROR" if is_err else ("  " if src in ("Existing Code", "Construction Phase") else ">>")
        print(f"  [{i:>3}/{total}] {ph_tag} {short:<38} → {code} ({conf}) {marker}")


# ── Review file writing ───────────────────────────────────────────────────────

def _write_review_file(review_path: Path, sector_table: dict[str, dict]) -> None:
    """Write review_for_approval.xlsx with Instructions and ISIC Mapping Review tabs."""
    wb = Workbook()

    ws_inst = wb.active
    ws_inst.title = "Instructions"
    _write_instructions_tab(ws_inst)

    ws_rev = wb.create_sheet("ISIC Mapping Review")
    _write_review_tab(ws_rev, sector_table)

    review_path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(review_path)


def _write_instructions_tab(ws) -> None:
    """Write plain-language instructions for the analyst."""
    content = [
        ("ISIC Code Review — Instructions", True, 13),
        ("", False, 11),
        ("What to do:", True, 11),
        ('1. Go to the "ISIC Mapping Review" tab.', False, 11),
        ("2. Each row represents a unique sector label + phase combination.", False, 11),
        ("   Orange rows = Under Construction (auto-coded to ISIC 410).", False, 11),
        ("   Blue rows = Operational with existing ENCORE codes (auto-parsed).", False, 11),
        ("   White/amber rows = Operational labels coded by Claude Chat.", False, 11),
        ('3. For ORANGE rows (Under Construction): ISIC 410 (Construction of buildings)', False, 11),
        ('   has been applied. Edit "Final ISIC Code" (col Q) if a specialist type applies:', False, 11),
        ('   421 (roads), 422 (utilities), 429 (civil engineering), 432 (installations),', False, 11),
        ('   433 (finishing), 439 (other specialist construction).', False, 11),
        ('4. For BLUE rows (Operational, existing code): check the ISIC hierarchy columns', False, 11),
        ('   for correctness. Edit "Final ISIC Code" only if the parsed code looks wrong.', False, 11),
        ('5. For WHITE/AMBER rows (Claude suggestions): check "Derived ISIC Code"', False, 11),
        ('   and read the "Reasoning" column. Edit "Final ISIC Code" where needed.', False, 11),
        ("6. Do NOT change any other columns.", False, 11),
        ('7. Add notes in the "Analyst Notes" column (col R) if useful.', False, 11),
        ("7. Save the file when done.", False, 11),
        ("8. Return to the terminal and press Enter.", False, 11),
        ("", False, 11),
        ("Colour coding:", True, 11),
        ("  Final ISIC Code — dark green = High / Auto | amber = Medium | red = Low or Error", False, 11),
        ("  Existing Code source rows — light blue background", False, 11),
        ("  Claude Suggestion rows — white background (amber if Low confidence)", False, 11),
        ("", False, 11),
        ("Important:", True, 11),
        ("  • Each row applies to ALL entities with that sector label AND phase.", False, 11),
        ("  • Do not add or remove rows.", False, 11),
        ("  • Do not rename or move this file.", False, 11),
        ("  • ISIC code lookup: https://unstats.un.org/unsd/classifications/Econ/isic", False, 11),
    ]

    for r, (text, bold, size) in enumerate(content, start=1):
        cell = ws.cell(row=r, column=1, value=text)
        cell.font      = Font(bold=bold, size=size)
        cell.alignment = Alignment(wrap_text=True)

    ws.column_dimensions["A"].width = 90
    eh.set_tab_colour(ws, eh.COLOURS["subheader"])


def _write_review_tab(ws, sector_table: dict[tuple[str, str], dict]) -> None:
    """Write the (sector label, phase) ISIC Mapping Review data tab."""
    from openpyxl.styles import PatternFill
    _LIGHT_BLUE   = PatternFill(fgColor="DCE6F1", fill_type="solid")  # operational, existing code
    _LIGHT_ORANGE = PatternFill(fgColor="FCE4D6", fill_type="solid")  # under construction

    n_cols = len(_REVIEW_HEADERS)
    eh.write_header_row(ws, 1, _REVIEW_HEADERS)

    for r, ((label, phase), s) in enumerate(sector_table.items(), start=2):
        source     = s.get("source", "")
        confidence = s.get("confidence", "")
        is_error   = s.get("derived_isic_code", "") in ("PARSE_ERROR", "API_ERROR")

        # Row background: orange = construction, light blue = operational existing, amber = error/low
        if phase == "Under Construction":
            for c in range(1, n_cols + 1):
                ws.cell(row=r, column=c).fill = _LIGHT_ORANGE
        elif source == "Existing Code":
            for c in range(1, n_cols + 1):
                ws.cell(row=r, column=c).fill = _LIGHT_BLUE
        elif is_error or confidence == "Low":
            eh.apply_row_flag(ws, r, n_cols)

        # Col 1: Sector Label
        ws.cell(row=r, column=1, value=label)
        # Col 2: Phase
        ws.cell(row=r, column=2, value=phase)
        # Col 3: Entity Count
        ws.cell(row=r, column=3, value=s.get("entity_count", 0))
        # Col 4: Representative Description
        ws.cell(row=r, column=4, value=s.get("rep_description", ""))
        # Col 5: Source
        ws.cell(row=r, column=5, value=source)
        # Col 6: Existing ENCORE Code (raw portfolio value — for reference)
        ws.cell(row=r, column=6, value=s.get("existing_raw", ""))
        # Col 7: Derived ISIC Code
        ws.cell(row=r, column=7, value=s.get("derived_isic_code", ""))
        # Cols 8–12: ENCORE hierarchy metadata
        ws.cell(row=r, column=8,  value=s.get("isic_section", ""))
        ws.cell(row=r, column=9,  value=s.get("isic_division", ""))
        ws.cell(row=r, column=10, value=s.get("isic_group", ""))
        ws.cell(row=r, column=11, value=s.get("isic_class_desc", ""))
        ws.cell(row=r, column=12, value=s.get("isic_level", ""))
        # Col 13: Confidence
        eh.apply_confidence_cell(ws, r, 13, confidence)
        # Cols 14–16: Reasoning and alternatives
        ws.cell(row=r, column=14, value=s.get("reasoning", ""))
        ws.cell(row=r, column=15, value=s.get("alternative_code", ""))
        ws.cell(row=r, column=16, value=s.get("alternative_label", ""))
        # Col 17: Final ISIC Code — pre-filled, editable
        ws.cell(row=r, column=17, value=s.get("derived_isic_code", ""))
        eh.apply_confidence_cell(ws, r, 17, confidence)
        # Col 18: Analyst Notes — blank
        ws.cell(row=r, column=18, value="")

    eh.freeze_and_fit(
        ws,
        freeze_cell="C2",
        col_widths={
            1: 32,  # Sector Label
            2: 18,  # Phase
            3: 10,  # Entity Count
            4: 42,  # Representative Description
            5: 20,  # Source
            6: 26,  # Existing ENCORE Code
            7: 14,  # Derived ISIC Code
            8: 30,  # ISIC Section
            9: 38,  # ISIC Division
            10: 30, # ISIC Group
            11: 38, # ISIC Class Description
            12: 10, # ISIC Level
            13: 12, # Confidence
            14: 52, # Reasoning
            15: 14, # Alternative Code
            16: 32, # Alternative Label
            17: 14, # Final ISIC Code
            18: 30, # Analyst Notes
        },
    )
    eh.set_tab_colour(ws, eh.COLOURS["header"])


# ── Analyst checkpoint ────────────────────────────────────────────────────────

def _analyst_checkpoint(
    run_output_dir: Path, review_path: Path, df: pd.DataFrame
) -> None:
    """
    Pause for analyst review, read back approved codes per sector label,
    map each label's approved code to all entities sharing it, write to state.
    """
    print("\n" + "─" * 60)
    print("ACTION NEEDED — ISIC code review required")
    print("─" * 60)
    print(f"  File to review: {review_path}")
    print()
    print("  • Each row = one sector label applied to all entities with that label")
    print("  • Check 'Derived ISIC Code' and the ISIC hierarchy columns")
    print("  • Edit 'Final ISIC Code' (col P) only where the code looks wrong")
    print("  • Do not change any other columns")
    print("  • Save the file when done")
    print()
    input("Press Enter when ready to continue... ")
    print()

    # Read back: (sector_label, phase) → final_isic_code
    approved_by_label = _read_final_codes_by_label(review_path)
    review_data       = _read_full_review_data_by_label(review_path)

    # Warn if any (label, phase) has no Final ISIC Code
    empty = [k for k, code in approved_by_label.items() if not code.strip()]
    if empty:
        print(f"  WARNING: {len(empty)} sector label(s) have no Final ISIC Code:")
        for lbl, ph in empty:
            print(f"    • {lbl} [{ph}]")
        print()
        input(
            "Entities in these sectors will be marked UNMATCHED.\n"
            "Press Enter to continue, or Ctrl+C to go back and complete the review: "
        )
        print()

    # Initialise pipeline state with all portfolio entities
    state = initialise_state(
        portfolio_filename=_PORTFOLIO_PATH.name,
        entities=_build_state_entities(df),
    )

    # Map each entity's (label, phase) to its approved ISIC code
    for _, row in df.iterrows():
        name  = str(row.get("Entity Name", "")).strip()
        label = str(row.get("Industry/Sector Label", "")).strip()
        phase = _normalise_phase(str(row.get("Notes", "")).strip())
        key   = (label, phase)
        code  = approved_by_label.get(key, "")
        updates: dict = {"approved_isic_code": code, "phase": phase}
        if key in review_data:
            updates["isic_mapping"] = review_data[key]
        try:
            state = update_entity_bulk(name, updates, state)
        except KeyError:
            print(f"  WARNING: Entity '{name}' not found in state — skipping.")

    n_coded = sum(1 for e in state.get("entities", [])
                  if e.get("approved_isic_code", "").strip())
    print(f"  {n_coded} of {len(df)} entities have an approved ISIC code.")


def _read_final_codes_by_label(review_path: Path) -> dict[tuple[str, str], str]:
    """
    Read Final ISIC Code column from the review file.
    Returns dict keyed by (sector_label, phase) tuple.
    Col 1 = sector label, col 2 = phase, col 17 = Final ISIC Code.
    """
    try:
        wb = load_workbook(review_path, data_only=True)
        ws = wb["ISIC Mapping Review"]
    except Exception as e:
        raise RuntimeError(
            f"Could not open the review file after you pressed Enter.\n"
            f"File: {review_path}\n"
            f"Please make sure it is saved and not open in Excel, then re-run.\n"
            f"Error: {e}"
        )

    codes: dict[tuple[str, str], str] = {}
    for row in ws.iter_rows(min_row=2, max_row=ws.max_row, values_only=True):
        if not row or not row[0]:
            continue
        label = str(row[0]).strip()
        phase = str(row[1] or "Operational").strip()
        code  = str(row[_FINAL_CODE_COL - 1] or "").strip()
        codes[(label, phase)] = code
    return codes


def _read_full_review_data_by_label(review_path: Path) -> dict[tuple[str, str], dict]:
    """Read all review columns keyed by (sector_label, phase)."""
    _FIELD_COLS = {
        5:  "source",             6:  "existing_encore_code",
        7:  "derived_isic_code",  8:  "isic_section",
        9:  "isic_division",      10: "isic_group",
        11: "isic_class_desc",    12: "isic_level",
        13: "confidence",         14: "reasoning",
        15: "alternative_code",   16: "alternative_label",
        17: "final_isic_code",    18: "analyst_notes",
    }
    try:
        wb = load_workbook(review_path, data_only=True)
        ws = wb["ISIC Mapping Review"]
    except Exception:
        return {}

    out: dict[tuple[str, str], dict] = {}
    for row in ws.iter_rows(min_row=2, max_row=ws.max_row, values_only=True):
        if not row or not row[0]:
            continue
        label = str(row[0]).strip()
        phase = str(row[1] or "Operational").strip()
        out[(label, phase)] = {
            field: (row[col - 1] if row[col - 1] is not None else "")
            for col, field in _FIELD_COLS.items()
        }
    return out


def _build_state_entities(df: pd.DataFrame) -> list[dict]:
    """Build the full entity list for pipeline state from the portfolio DataFrame."""
    return [
        {
            "entity_name":          str(row.get("Entity Name", "")).strip(),
            "type":                 str(row.get("Type", "")).strip(),
            "description":          str(row.get("Description of Activity", "")).strip(),
            "sector_label":         str(row.get("Industry/Sector Label", "")).strip(),
            "country":              str(row.get("Country", "")).strip(),
            "existing_isic_code":   str(row.get("Existing ISIC Code", "")).strip(),
            "latitude":             str(row.get("Latitude", "")).strip(),
            "longitude":            str(row.get("Longitude", "")).strip(),
            "supply_chain_tier":    str(row.get("Supply Chain Tier", "")).strip(),
            "supply_chain_control": str(row.get("Supply Chain Control", "")).strip(),
            "financial_exposure":   str(row.get("Financial Exposure", "")).strip(),
            "currency":             str(row.get("Currency", "")).strip(),
            "notes":                str(row.get("Notes", "")).strip(),
        }
        for _, row in df.iterrows()
    ]


# ── Sub-step 2: ENCORE rating mapping ─────────────────────────────────────────

def _run_encore_ratings(run_output_dir: Path) -> None:
    """
    Match each entity's approved ISIC code to ENCORE dependency and pressure ratings,
    score and rank entities, write 01_ENCORE_output.xlsx, update pipeline state.
    """
    print("\n── Sub-step 2: ENCORE rating mapping ──────────────────────────")

    state    = load_state()
    entities = state.get("entities", [])
    if not entities:
        raise RuntimeError(
            "No entities found in pipeline state.\n"
            "Sub-step 1 must complete successfully before sub-step 2 can run."
        )

    print("\nLoading ENCORE rating matrices ...")
    df_dep    = load_dependency_ratings(_ENCORE_DIR)
    df_pres   = load_pressure_ratings(_ENCORE_DIR)
    dep_cols  = get_rating_columns(df_dep)
    pres_cols = get_rating_columns(df_pres)
    print(
        f"  {len(dep_cols)} dependency dimensions, "
        f"{len(pres_cols)} pressure dimensions."
    )

    print("\nMatching entities to ENCORE ratings ...")
    total = len(entities)
    for i, entity in enumerate(entities, start=1):
        name = entity.get("entity_name", f"Entity {i}")
        code = str(entity.get("approved_isic_code", "")).strip()

        if not code or not validate_isic_code(code):
            _log_match(i, total, name, "UNMATCHED", 0.0, 0.0)
            log_data_gap(
                "01", name,
                "No valid approved ISIC code — entity is UNMATCHED in ENCORE output."
            )
            state = update_entity_bulk(name, {
                "encore_match": "UNMATCHED",
                "dep_ratings": {}, "pres_ratings": {},
                "dep_score": 0.0, "pres_score": 0.0,
                "combined_score": 0.0,
                "top_dependency": "", "top_pressure": "",
            }, state)
            continue

        dep_row  = match_isic(code, df_dep)
        pres_row = match_isic(code, df_pres)

        if dep_row is None:
            match_label  = "UNMATCHED"
            dep_ratings  = {}
        else:
            match_label  = _match_label(code, dep_row, dep_cols)
            dep_ratings  = {c: str(dep_row.get(c, "")).strip() for c in dep_cols}

        pres_ratings = (
            {c: str(pres_row.get(c, "")).strip() for c in pres_cols}
            if pres_row is not None else {}
        )

        dep_score  = compute_numeric_score(dep_ratings)
        pres_score = compute_numeric_score(pres_ratings)
        combined   = round((dep_score + pres_score) / 2, 2)

        _log_match(i, total, name, match_label, dep_score, pres_score)

        state = update_entity_bulk(name, {
            "encore_match":   match_label,
            "dep_ratings":    dep_ratings,
            "pres_ratings":   pres_ratings,
            "dep_score":      dep_score,
            "pres_score":     pres_score,
            "combined_score": combined,
            "top_dependency": get_top_dimension(dep_ratings),
            "top_pressure":   get_top_dimension(pres_ratings),
        }, state)

    # Write output workbook
    output_path = run_output_dir / _OUTPUT_FILENAME
    review_path = run_output_dir / _REVIEW_FILENAME
    print(f"\nWriting ENCORE output: {output_path}")
    _write_encore_output(output_path, state, df_dep, df_pres, dep_cols, pres_cols, review_path)
    print("  Done.")

    mark_module_complete("01", state)
    print("  Module 01 marked complete in pipeline state.")


def _match_label(code: str, dep_row, dep_cols: list[str]) -> str:
    """Determine whether the ENCORE match was exact or a prefix fallback."""
    # Find the class column value from the matched row
    for col_name in ("ISIC Class", "Class"):
        if col_name in dep_row.index:
            matched = str(dep_row[col_name]).strip()
            if matched == code.strip():
                return "Exact"
            return f"Prefix-{len(matched)}"
    return "Matched"


def _log_match(
    i: int, total: int, name: str, match_label: str,
    dep_score: float, pres_score: float
) -> None:
    """Print a one-line match result to the console."""
    marker = "⚠" if match_label == "UNMATCHED" else "✓"
    print(
        f"  [{i:>3}/{total}] {name[:42]:<42} "
        f"→ {match_label:<10} dep={dep_score:.1f} pres={pres_score:.1f} {marker}"
    )


# ── ENCORE output workbook ────────────────────────────────────────────────────

# Dependency dimensions classified as "social" — excluded from cols 57–58 counts.
_SOCIAL_DEPS: set[str] = {
    "Recreation related services",
    "Visual amenity services",
    "Education, scientific and research services",
    "Spiritual, artistic and symbolic services",
}

# Rating string → numeric score (matches ENCORE template convention)
_RATING_TO_NUM: dict[str, int] = {"VH": 5, "H": 4, "M": 3, "L": 2, "VL": 1, "N": 0}


def _to_numeric(rating: str) -> int | str:
    """Convert ENCORE rating string to integer score, or 'No Data' if blank."""
    r = str(rating).strip()
    if r in _RATING_TO_NUM:
        return _RATING_TO_NUM[r]
    return "No Data"


def _write_encore_output(
    output_path: Path,
    state: dict,
    df_dep: pd.DataFrame,
    df_pres: pd.DataFrame,
    dep_cols: list[str],
    pres_cols: list[str],
    review_path: Path,
) -> None:
    """Write 01_ENCORE_output.xlsx matching the ENCORE results template structure."""
    entities = state.get("entities", [])
    wb = Workbook()

    # Tab 1: ENCORE results — main output matching the template
    ws_results = wb.active
    ws_results.title = "ENCORE results"
    _write_encore_results_tab(ws_results, entities, dep_cols, pres_cols, df_dep)

    # Tab 2: ISIC Mapping Review — audit trail copy
    ws_isic = wb.create_sheet("ISIC Mapping Review")
    _copy_review_tab_to_workbook(ws_isic, review_path)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(output_path)


def _write_encore_results_tab(
    ws,
    entities: list[dict],
    dep_cols: list[str],
    pres_cols: list[str],
    df_dep: pd.DataFrame,
) -> None:
    """
    Write the 'ENCORE results' tab matching the template exactly.

    Layout (cols are 1-indexed):
      Col  1 (A): empty spacer
      Cols 2–9  : entity info (Project, Description, Financial Exposure, Type,
                  ISIC code, ISIC Section, ISIC Division, ISIC Group)
      Col  10   : Overall pressure
      Cols 11–23: 13 pressure dimensions
      Cols 24–26: pressure summary (#VH, #H, #VH or H)
      Col  27   : Overall dependence
      Cols 28–52: 25 dependency dimensions
      Cols 53–58: dependency summary counts

    Row 1: empty
    Row 2: merged section headers (General information / IMPACT / DEPENDENCE)
    Row 3: merged sub-section headers (Portfolio information / Classification / Impact / Dependences)
    Row 4: column headers
    Row 5+: data
    """
    from openpyxl.styles import PatternFill

    _HEADER_FILL   = eh.FILLS["header"]
    _SUB_FILL      = eh.FILLS["subheader"]
    _WHITE_FONT    = Font(color="FFFFFF", bold=True, size=11)
    _WHITE_FONT_NB = Font(color="FFFFFF", bold=False, size=11)
    _COL_HDR_FONT  = Font(bold=True, size=10)
    _CENTER        = Alignment(horizontal="center", vertical="center", wrap_text=True)
    _WRAP          = Alignment(wrap_text=True, vertical="top")

    # ── Column layout constants ───────────────────────────────────────────────
    C_PROJECT    = 2   # B
    C_DESC       = 3   # C
    C_WEIGHT     = 4   # D
    C_FUND       = 5   # E
    C_ISIC_CODE  = 6   # F
    C_ISIC_SEC   = 7   # G
    C_ISIC_DIV   = 8   # H
    C_ISIC_GRP   = 9   # I
    C_OVR_PRES   = 10  # J
    C_PRES_START = 11  # K  — first individual pressure dimension
    C_PRES_END   = C_PRES_START + len(pres_cols) - 1          # W (col 23 for 13 dims)
    C_VH_PRES    = C_PRES_END + 1                             # X (24)
    C_H_PRES     = C_PRES_END + 2                             # Y (25)
    C_VHH_PRES   = C_PRES_END + 3                             # Z (26)
    C_OVR_DEP    = C_PRES_END + 4                             # AA (27)
    C_DEP_START  = C_OVR_DEP + 1                              # AB (28)
    C_DEP_END    = C_DEP_START + len(dep_cols) - 1            # AZ (52)
    C_VH_DEP     = C_DEP_END + 1                              # BA (53)
    C_H_DEP      = C_DEP_END + 2                              # BB (54)
    C_NODATA_DEP = C_DEP_END + 3                              # BC (55)
    C_VHH_DEP    = C_DEP_END + 4                              # BD (56)
    C_VH_DEP_NS  = C_DEP_END + 5                              # BE (57) excl social
    C_VHH_DEP_NS = C_DEP_END + 6                              # BF (58) excl social
    C_LAST       = C_VHH_DEP_NS

    # ── Row 1: empty ─────────────────────────────────────────────────────────
    # (leave blank)

    # ── Row 2: section headers ────────────────────────────────────────────────
    def _section_header(ws, r, c_start, c_end, text):
        ws.merge_cells(start_row=r, start_column=c_start, end_row=r, end_column=c_end)
        cell = ws.cell(row=r, column=c_start, value=text)
        cell.fill      = _HEADER_FILL
        cell.font      = _WHITE_FONT
        cell.alignment = _CENTER

    _section_header(ws, 2, C_PROJECT,  C_ISIC_GRP,   "General information")
    _section_header(ws, 2, C_OVR_PRES, C_VHH_PRES,   "IMPACT")
    _section_header(ws, 2, C_OVR_DEP,  C_LAST,        "DEPENDENCE")

    # ── Row 3: sub-section headers ────────────────────────────────────────────
    def _sub_header(ws, r, c_start, c_end, text):
        ws.merge_cells(start_row=r, start_column=c_start, end_row=r, end_column=c_end)
        cell = ws.cell(row=r, column=c_start, value=text)
        cell.fill      = _SUB_FILL
        cell.font      = _WHITE_FONT_NB
        cell.alignment = _CENTER

    _sub_header(ws, 3, C_PROJECT,   C_FUND,       "Portfolio information")
    _sub_header(ws, 3, C_ISIC_CODE, C_ISIC_GRP,  "Classification")
    _sub_header(ws, 3, C_OVR_PRES,  C_VHH_PRES,  "Impact")
    _sub_header(ws, 3, C_OVR_DEP,   C_LAST,       "Dependences")

    # ── Row 4: column headers ─────────────────────────────────────────────────
    def _col_hdr(ws, r, c, text):
        cell = ws.cell(row=r, column=c, value=text)
        cell.font      = _COL_HDR_FONT
        cell.alignment = _CENTER
        cell.fill      = eh.FILLS["subheader"]
        cell.font      = Font(color="FFFFFF", bold=True, size=10)

    r4 = 4
    _col_hdr(ws, r4, C_PROJECT,   "Project")
    _col_hdr(ws, r4, C_DESC,      "Description")
    _col_hdr(ws, r4, C_WEIGHT,    "Financial Exposure")
    _col_hdr(ws, r4, C_FUND,      "Type")
    _col_hdr(ws, r4, C_ISIC_CODE, "ISIC code - operations")
    _col_hdr(ws, r4, C_ISIC_SEC,  "ISIC Section - Operations")
    _col_hdr(ws, r4, C_ISIC_DIV,  "ISIC Division - Operations")
    _col_hdr(ws, r4, C_ISIC_GRP,  "ISIC Group - Operations")
    _col_hdr(ws, r4, C_OVR_PRES,  "Overall pressure")
    for i, dim in enumerate(pres_cols):
        _col_hdr(ws, r4, C_PRES_START + i, f"Pressure: {dim}")
    _col_hdr(ws, r4, C_VH_PRES,   "#VH")
    _col_hdr(ws, r4, C_H_PRES,    "#H")
    _col_hdr(ws, r4, C_VHH_PRES,  "#VH or H")
    _col_hdr(ws, r4, C_OVR_DEP,   "Overall dependence")
    for i, dim in enumerate(dep_cols):
        _col_hdr(ws, r4, C_DEP_START + i, f"Dependency: {dim}")
    _col_hdr(ws, r4, C_VH_DEP,    "Number of Dependencies scored as Very High")
    _col_hdr(ws, r4, C_H_DEP,     "Number of Dependencies scored as High")
    _col_hdr(ws, r4, C_NODATA_DEP,"Number of No Data Scores for Dependencies")
    _col_hdr(ws, r4, C_VHH_DEP,   "Number of Dependencies scored as Very High or High")
    _col_hdr(ws, r4, C_VH_DEP_NS, "Number of Dependencies scored as Very High (excluding Social Dependencies)")
    _col_hdr(ws, r4, C_VHH_DEP_NS,"Number of Dependencies scored as Very High or High (excluding Social Dependencies)")

    # ── Data rows ─────────────────────────────────────────────────────────────
    for r, entity in enumerate(entities, start=5):
        name  = entity.get("entity_name", "")
        code  = str(entity.get("approved_isic_code", "")).strip()

        # ISIC hierarchy from ENCORE lookup
        meta  = get_isic_metadata(code, df_dep) if code else {}

        ws.cell(row=r, column=C_PROJECT,   value=name)
        ws.cell(row=r, column=C_DESC,      value=entity.get("description", ""))
        ws.cell(row=r, column=C_WEIGHT,    value=entity.get("financial_exposure", "") or None)
        ws.cell(row=r, column=C_FUND,      value=entity.get("type", ""))
        ws.cell(row=r, column=C_ISIC_CODE, value=code or None)
        ws.cell(row=r, column=C_ISIC_SEC,  value=meta.get("isic_section", ""))
        ws.cell(row=r, column=C_ISIC_DIV,  value=meta.get("isic_division", ""))
        ws.cell(row=r, column=C_ISIC_GRP,  value=meta.get("isic_group", ""))

        # Pressure scores
        pres_ratings = entity.get("pres_ratings", {})
        pres_nums    = [_to_numeric(pres_ratings.get(d, "")) for d in pres_cols]
        pres_int     = [v for v in pres_nums if isinstance(v, int)]
        n_vh_pres    = sum(1 for v in pres_int if v == 5)
        n_h_pres     = sum(1 for v in pres_int if v == 4)

        ws.cell(row=r, column=C_OVR_PRES,  value=n_vh_pres + n_h_pres)
        for i, val in enumerate(pres_nums):
            ws.cell(row=r, column=C_PRES_START + i, value=val)
        ws.cell(row=r, column=C_VH_PRES,   value=n_vh_pres)
        ws.cell(row=r, column=C_H_PRES,    value=n_h_pres)
        ws.cell(row=r, column=C_VHH_PRES,  value=n_vh_pres + n_h_pres)

        # Dependency scores
        dep_ratings = entity.get("dep_ratings", {})
        dep_nums    = [_to_numeric(dep_ratings.get(d, "")) for d in dep_cols]
        dep_int     = [v for v in dep_nums if isinstance(v, int)]
        n_vh_dep    = sum(1 for v in dep_int if v == 5)
        n_h_dep     = sum(1 for v in dep_int if v == 4)
        n_nodata    = sum(1 for v in dep_nums if v == "No Data")

        # Counts excluding social dependencies
        dep_ns_nums  = [
            _to_numeric(dep_ratings.get(d, ""))
            for d in dep_cols if d not in _SOCIAL_DEPS
        ]
        dep_ns_int   = [v for v in dep_ns_nums if isinstance(v, int)]
        n_vh_dep_ns  = sum(1 for v in dep_ns_int if v == 5)
        n_vhh_dep_ns = sum(1 for v in dep_ns_int if v >= 4)

        ws.cell(row=r, column=C_OVR_DEP,    value=n_vh_dep + n_h_dep)
        for i, val in enumerate(dep_nums):
            ws.cell(row=r, column=C_DEP_START + i, value=val)
        ws.cell(row=r, column=C_VH_DEP,     value=n_vh_dep)
        ws.cell(row=r, column=C_H_DEP,      value=n_h_dep)
        ws.cell(row=r, column=C_NODATA_DEP, value=n_nodata)
        ws.cell(row=r, column=C_VHH_DEP,    value=n_vh_dep + n_h_dep)
        ws.cell(row=r, column=C_VH_DEP_NS,  value=n_vh_dep_ns)
        ws.cell(row=r, column=C_VHH_DEP_NS, value=n_vhh_dep_ns)

    # ── Column widths & freeze ────────────────────────────────────────────────
    ws.column_dimensions["A"].width = 3   # empty spacer
    col_widths = {
        C_PROJECT:   30, C_DESC:     40, C_WEIGHT: 16, C_FUND:     12,
        C_ISIC_CODE: 16, C_ISIC_SEC: 32, C_ISIC_DIV: 32, C_ISIC_GRP: 30,
        C_OVR_PRES:  14, C_VH_PRES:   6, C_H_PRES:  6, C_VHH_PRES: 8,
        C_OVR_DEP:   14, C_VH_DEP:    8, C_H_DEP:   8, C_NODATA_DEP: 8,
        C_VHH_DEP:   8,  C_VH_DEP_NS: 8, C_VHH_DEP_NS: 8,
    }
    # Pressure dimension columns
    for i in range(len(pres_cols)):
        col_widths[C_PRES_START + i] = 10
    # Dependency dimension columns
    for i in range(len(dep_cols)):
        col_widths[C_DEP_START + i] = 10

    eh.freeze_and_fit(ws, freeze_cell="B5", col_widths=col_widths, default_width=10)

    # Row heights for header rows
    ws.row_dimensions[2].height = 22
    ws.row_dimensions[3].height = 20
    ws.row_dimensions[4].height = 60  # tall to show wrapped column names

    eh.set_tab_colour(ws, eh.COLOURS["header"])


def _copy_review_tab_to_workbook(ws, review_path: Path) -> None:
    """Copy the ISIC Mapping Review tab from the review file into the output workbook."""
    if not review_path.exists():
        ws.cell(row=1, column=1,
                value="Review file not found — run sub-step 1 first.")
        return
    try:
        src_wb = load_workbook(review_path, data_only=True)
        src_ws = src_wb["ISIC Mapping Review"]
    except Exception as e:
        ws.cell(row=1, column=1, value=f"Could not copy review file: {e}")
        return

    eh.write_header_row(ws, 1, _REVIEW_HEADERS)

    for r_idx, row in enumerate(
        src_ws.iter_rows(min_row=2, max_row=src_ws.max_row, values_only=True), start=2
    ):
        if not row:
            continue
        for c_idx, val in enumerate(row, start=1):
            ws.cell(row=r_idx, column=c_idx, value=val)

    eh.freeze_and_fit(ws, freeze_cell="B2", default_width=16)
    eh.set_tab_colour(ws, eh.COLOURS["subheader"])
