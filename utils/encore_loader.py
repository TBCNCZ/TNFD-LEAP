"""
ENCORE CSV loading and ISIC matching utilities.

All ENCORE data access in module code must go through this module.
Never read the ENCORE CSVs directly in module code.

ENCORE CSV structure notes
--------------------------
The ENCORE dependency and pressure CSVs use a unique code format such as
"A_1_14_141" (Class-level) or "A_3_32" (Group-level).  The final numeric
segment is the raw ISIC code WITHOUT leading zeros for Section-A codes.
This module derives a proper zero-padded numeric ISIC code from that raw
value and stores it in a synthetic column "_isic_code" added at load time.

The "ISIC Class" column contains *descriptions*, not numeric codes.
The "ISIC Group" column contains descriptions for Group-level rows.
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd

# ── Column name constants (after BOM strip) ───────────────────────────────────

_UID_COL         = "ISIC Unique code"
_SECTION_COL     = "ISIC Section"
_DIVISION_COL    = "ISIC Division"
_GROUP_COL       = "ISIC Group"
_CLASS_COL       = "ISIC Class"
_LEVEL_COL       = "ISIC level used for analysis"

# Synthetic column added by this module — contains the zero-padded numeric code
_ISIC_CODE_COL   = "_isic_code"

# All non-rating columns (used by get_rating_columns to strip metadata)
_METADATA_COLS: set[str] = {
    _UID_COL, _SECTION_COL, _DIVISION_COL, _GROUP_COL, _CLASS_COL,
    _LEVEL_COL, _ISIC_CODE_COL,
    # Legacy / alternate spellings that appear in some ENCORE CSV versions
    "Section", "Division", "Group", "Class", "Sub-industry",
    "Sub industry", "Description", "Industry",
}

# Expected file names within the encore data directory
_DEP_FILENAME  = "06. Dependency mat ratings.csv"
_PRES_FILENAME = "07. Pressure mat ratings.csv"


# ── Code parsing ─────────────────────────────────────────────────────────────

def parse_encore_code(raw_code: str) -> str:
    """
    Parse an ENCORE unique code or plain ISIC code into a zero-padded numeric ISIC code.

    Handles three input formats:
      - ENCORE unique code: "N_81_813_8130" → "8130"
      - ENCORE unique code (short): "A_3_32"    → "032"
      - Plain numeric ISIC code:   "8130"       → "8130"
      - Empty / None               → ""

    The last underscore-delimited segment is the numeric code. Padding:
      4+ raw digits → returned as-is (already standard)
      3 raw digits  → zero-padded to 4 for Class-level, left as 3 for Group
      We use simple length heuristic: 3-char segments → pad to 3 (Group-level)
      because ENCORE Class codes with leading zeros appear as 3 digits raw
      (e.g. "141" → "0141").

    Args:
        raw_code: The raw value from the portfolio "Existing ISIC Code" column.

    Returns:
        Zero-padded numeric ISIC code string, or "" if input is empty/unrecognisable.
    """
    if not raw_code or not str(raw_code).strip():
        return ""
    cleaned = str(raw_code).strip()

    if "_" in cleaned:
        # ENCORE unique code — numeric code is the last segment
        raw = cleaned.split("_")[-1]
        if not raw.isdigit():
            return ""
        # 3-char segments → Class level (Agriculture codes like 141 → 0141)
        # 4-char segments → Class level (e.g. 8130 → 8130)
        # 2-char segments → Group level (e.g. 32 → 032)
        if len(raw) <= 2:
            return raw.zfill(3)   # Group/Division level
        elif len(raw) == 3:
            return raw.zfill(4)   # Class level with leading zero
        else:
            return raw            # Already 4 digits
    else:
        # Plain numeric ISIC code — return as-is if it looks valid
        if cleaned.isdigit() and 1 <= len(cleaned) <= 4:
            return cleaned
        return ""


def get_isic_metadata(code: str, dep_df: pd.DataFrame) -> dict[str, str]:
    """
    Return ISIC descriptive metadata for a given numeric ISIC code.

    Looks up the code in the ENCORE dependency DataFrame and returns all
    available hierarchy labels. Returns empty strings for fields not found.

    Args:
        code: Zero-padded numeric ISIC code (from parse_encore_code or analyst input).
        dep_df: Dependency ratings DataFrame from load_dependency_ratings().

    Returns:
        Dict with keys: isic_code, isic_section, isic_division, isic_group,
        isic_class_desc, isic_level. All values are strings.
    """
    row = match_isic(code, dep_df)
    if row is None:
        return {
            "isic_code":        code,
            "isic_section":     "",
            "isic_division":    "",
            "isic_group":       "",
            "isic_class_desc":  "",
            "isic_level":       "",
        }

    level = str(row.get(_LEVEL_COL, "")).strip()
    # At Class level, the description is in ISIC Class column;
    # at Group level it's in ISIC Group (ISIC Class is blank for Group rows).
    if level == "Class":
        desc = str(row.get(_CLASS_COL, "")).strip()
    else:
        desc = str(row.get(_GROUP_COL, "")).strip()

    return {
        "isic_code":       str(row.get(_ISIC_CODE_COL, code)).strip(),
        "isic_section":    str(row.get(_SECTION_COL,   "")).strip(),
        "isic_division":   str(row.get(_DIVISION_COL,  "")).strip(),
        "isic_group":      str(row.get(_GROUP_COL,     "")).strip(),
        "isic_class_desc": desc,
        "isic_level":      level,
    }


# ── Public loading functions ──────────────────────────────────────────────────

def load_dependency_ratings(encore_dir: Path) -> pd.DataFrame:
    """
    Load the ENCORE dependency ratings CSV.

    Args:
        encore_dir: Path to the data/encore/ directory.

    Returns:
        DataFrame with one row per ISIC sector and one column per ecosystem
        service dependency dimension, plus ISIC metadata columns and a
        synthetic '_isic_code' column containing the zero-padded numeric code.

    Raises:
        FileNotFoundError: If the file is not found at the expected path.
    """
    path = encore_dir / _DEP_FILENAME
    if not path.exists():
        raise FileNotFoundError(
            f"ENCORE dependency ratings file not found.\n"
            f"Expected location: {path}\n"
            f"Please place the file in the data/encore/ folder and try again."
        )
    df = pd.read_csv(path, dtype=str, encoding="latin-1").fillna("")
    df = _normalise_columns(df)
    df = _add_isic_code_column(df)
    return df


def load_pressure_ratings(encore_dir: Path) -> pd.DataFrame:
    """
    Load the ENCORE pressure ratings CSV.

    Args:
        encore_dir: Path to the data/encore/ directory.

    Returns:
        DataFrame with one row per ISIC sector and one column per pressure
        driver dimension, plus ISIC metadata columns and a synthetic
        '_isic_code' column containing the zero-padded numeric code.

    Raises:
        FileNotFoundError: If the file is not found at the expected path.
    """
    path = encore_dir / _PRES_FILENAME
    if not path.exists():
        raise FileNotFoundError(
            f"ENCORE pressure ratings file not found.\n"
            f"Expected location: {path}\n"
            f"Please place the file in the data/encore/ folder and try again."
        )
    df = pd.read_csv(path, dtype=str, encoding="latin-1").fillna("")
    df = _normalise_columns(df)
    df = _add_isic_code_column(df)
    return df


# ── Reference list for Claude prompts ────────────────────────────────────────

def get_isic_reference_list(dep_df: pd.DataFrame) -> pd.DataFrame:
    """
    Extract a deduplicated ISIC reference table from the dependency DataFrame.

    Returns one row per unique ISIC code. Class-level entries (4-digit codes)
    and Group-level entries (3-digit codes) are both included — analysts may
    map to either level depending on available precision.

    Args:
        dep_df: Dependency ratings DataFrame from load_dependency_ratings().

    Returns:
        DataFrame with columns: isic_code, description, level, section.
        Sorted by isic_code ascending.
    """
    rows = []
    for _, row in dep_df.iterrows():
        code  = row.get(_ISIC_CODE_COL, "").strip()
        level = row.get(_LEVEL_COL, "").strip()
        if not code:
            continue

        # Use the most specific available description
        if level == "Class":
            desc = row.get(_CLASS_COL, "").strip()
        else:
            # Group-level: description is in the Group column
            desc = row.get(_GROUP_COL, "").strip()

        section = row.get(_SECTION_COL, "").strip()
        rows.append({"isic_code": code, "description": desc,
                     "level": level, "section": section})

    ref = pd.DataFrame(rows).drop_duplicates(subset=["isic_code"])
    ref = ref[ref["isic_code"] != ""]
    return ref.sort_values("isic_code").reset_index(drop=True)


def format_isic_reference_for_prompt(ref_df: pd.DataFrame) -> str:
    """
    Format the ISIC reference table as a compact pipe-delimited string for prompt injection.

    Produces one line per ISIC code:
        code|description|level

    Args:
        ref_df: DataFrame from get_isic_reference_list().

    Returns:
        Multi-line string suitable for embedding in a Claude prompt.
    """
    lines = []
    for _, row in ref_df.iterrows():
        code  = str(row.get("isic_code", "")).strip()
        desc  = str(row.get("description", "")).strip()
        level = str(row.get("level", "")).strip()
        lines.append(f"{code}|{desc}|{level}")
    return "\n".join(lines)


# ── ISIC matching ─────────────────────────────────────────────────────────────

def match_isic(code: str | None, df: pd.DataFrame) -> pd.Series | None:
    """
    Match an ISIC code to a row in an ENCORE ratings DataFrame.

    Uses the synthetic '_isic_code' column (zero-padded numeric code) for
    matching.  Strategy: exact match first, then progressive prefix fallback:
    4-digit → 3-digit prefix → 2-digit prefix → 1-digit prefix.

    Args:
        code: ISIC code string (1–4 digits). May be None or empty.
        df: ENCORE ratings DataFrame (dependency or pressure) from this module.

    Returns:
        The first matching DataFrame row as a Series, or None if no match found.
    """
    if not code:
        return None

    clean = str(code).strip()
    codes = df[_ISIC_CODE_COL].str.strip()

    # Exact match
    exact = df[codes == clean]
    if not exact.empty:
        return exact.iloc[0]

    # Progressive prefix fallback
    for length in range(len(clean) - 1, 0, -1):
        prefix  = clean[:length]
        matches = df[codes.str.startswith(prefix)]
        if not matches.empty:
            return matches.iloc[0]

    return None


# ── Rating column utilities ───────────────────────────────────────────────────

def get_rating_columns(df: pd.DataFrame) -> list[str]:
    """
    Return only the rating dimension column names from an ENCORE DataFrame.

    Strips all ISIC metadata columns so the result contains only the columns
    that carry VH / H / M / L / VL / N rating values.

    Args:
        df: ENCORE ratings DataFrame (dependency or pressure).

    Returns:
        List of column name strings representing rating dimensions.
    """
    return [c for c in df.columns if c not in _METADATA_COLS]


def compute_numeric_score(ratings: dict[str, str]) -> float:
    """
    Convert a dimension → rating mapping into a normalised numeric score (0–5).

    Score = (sum of RATING_ORDER values) / (number of dimensions × 5) × 5

    Args:
        ratings: Mapping of dimension name → rating string (VH / H / M / L / VL / N).
                 Empty string or unrecognised ratings contribute 0.

    Returns:
        Normalised score between 0.0 and 5.0, rounded to 2 decimal places.
    """
    from utils.excel_helpers import RATING_ORDER  # avoid circular import at module level

    if not ratings:
        return 0.0

    raw       = sum(RATING_ORDER.get(v.strip(), 0) for v in ratings.values())
    max_score = len(ratings) * 5
    return round((raw / max_score) * 5, 2) if max_score else 0.0


def get_top_dimension(ratings: dict[str, str]) -> str:
    """
    Return the dimension name with the highest rating value.

    If multiple dimensions share the highest rating, returns the first
    alphabetically. Returns an empty string if ratings is empty.

    Args:
        ratings: Mapping of dimension name → rating string.

    Returns:
        Dimension name string, or "" if ratings is empty.
    """
    from utils.excel_helpers import RATING_ORDER

    if not ratings:
        return ""

    return max(ratings.keys(), key=lambda d: RATING_ORDER.get(ratings[d].strip(), 0))


# ── Internal helpers ──────────────────────────────────────────────────────────

def _normalise_columns(df: pd.DataFrame) -> pd.DataFrame:
    """Strip UTF-8 BOM (appearing as latin-1 bytes) and trailing spaces from column names."""
    df.columns = [
        c.encode("latin-1").decode("utf-8", errors="replace").lstrip("\ufeff").strip()
        for c in df.columns
    ]
    return df


def _add_isic_code_column(df: pd.DataFrame) -> pd.DataFrame:
    """
    Derive a zero-padded numeric ISIC code and add it as column '_isic_code'.

    ISIC codes in the ENCORE CSV are encoded in the unique code field as the
    last underscore-delimited segment (e.g. '141' from 'A_1_14_141').
    They are then zero-padded to match standard ISIC notation:
      Class-level  → 4 digits (e.g. '0141')
      Group-level  → 3 digits (e.g. '014')
      Division-level → 2 digits
    """
    if _UID_COL not in df.columns:
        df[_ISIC_CODE_COL] = ""
        return df

    level_col_name = _LEVEL_COL if _LEVEL_COL in df.columns else None

    codes = []
    for _, row in df.iterrows():
        uid   = str(row.get(_UID_COL, "")).strip()
        level = str(row.get(level_col_name, "")).strip() if level_col_name else "Group"

        if not uid:
            codes.append("")
            continue

        raw = uid.split("_")[-1]
        if level == "Class":
            codes.append(raw.zfill(4))
        elif level == "Group":
            codes.append(raw.zfill(3))
        else:
            codes.append(raw.zfill(2))

    df[_ISIC_CODE_COL] = codes
    return df


def _find_col(df: pd.DataFrame, candidates: list[str], required: bool = True) -> str:
    """
    Return the first candidate column name found in df.

    Args:
        df: DataFrame to search.
        candidates: Column name candidates in priority order.
        required: If True, raises ValueError when none are found.

    Returns:
        Matching column name, or "" when required=False and nothing is found.

    Raises:
        ValueError: If required=True and no candidate is found.
    """
    for c in candidates:
        if c in df.columns:
            return c
    if required:
        raise ValueError(
            f"Could not find an expected column in the ENCORE data.\n"
            f"Looked for (in order): {candidates}\n"
            f"Columns present in file: {list(df.columns)}\n"
            f"Please check that you are using the correct ENCORE CSV file."
        )
    return ""
