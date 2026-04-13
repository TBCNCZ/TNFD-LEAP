"""
Shared openpyxl styling utilities for the Nature Risk Assessment Pipeline.

All Excel styling must be imported from this module — no local style definitions
in module code. Modules must never define their own fills, fonts, borders or colour maps.
"""
from __future__ import annotations

from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.worksheet import Worksheet

# ── Colour hex codes ──────────────────────────────────────────────────────────

COLOURS: dict[str, str] = {
    # ENCORE rating fills
    "VH":        "8B0000",  # dark red
    "H":         "FF0000",  # red
    "M":         "FFC000",  # amber
    "L":         "70AD47",  # green
    "VL":        "375623",  # dark green
    "N":         "A6A6A6",  # grey
    # Chrome fills
    "header":    "1F3864",  # dark blue
    "subheader": "2E75B6",  # mid blue
    # Review file fills
    "flag_row":  "FFF2CC",  # light amber — flagged entity rows
    "correct":   "375623",  # dark green — existing code correct
    "incorrect": "FF0000",  # red — existing code incorrect
    "plausible": "FFC000",  # amber — plausible but suboptimal
    "no_code":   "A6A6A6",  # grey — no existing code
    "conf_high": "375623",  # dark green — High confidence
    "conf_med":  "FFC000",  # amber — Medium confidence
    "conf_low":  "FF0000",  # red — Low confidence
    # Summary quartile fills
    "q1_red":    "FF0000",  # top quartile
    "q2_amber":  "FFC000",  # second quartile
    "q3_lgreen": "70AD47",  # third quartile
    "q4_dgreen": "375623",  # bottom quartile
}

# Rating order — used for sorting and numeric scoring
RATING_ORDER: dict[str, int] = {
    "VH": 5,
    "H":  4,
    "M":  3,
    "L":  2,
    "VL": 1,
    "N":  0,
}

# ── Internal fill/font builders ───────────────────────────────────────────────

def _fill(hex_colour: str) -> PatternFill:
    """Return a solid PatternFill for the given hex colour string."""
    return PatternFill(fill_type="solid", fgColor=hex_colour)


FILLS: dict[str, PatternFill] = {k: _fill(v) for k, v in COLOURS.items()}

# Pre-built fonts to avoid repeated object creation
_FONT_WHITE_BOLD = Font(color="FFFFFF", bold=True)
_FONT_WHITE      = Font(color="FFFFFF")
_FONT_BLACK_BOLD = Font(color="000000", bold=True)
_FONT_BLACK      = Font(color="000000")

# Pre-built alignments
_ALIGN_CENTER  = Alignment(horizontal="center", vertical="center", wrap_text=True)
_ALIGN_LEFT    = Alignment(horizontal="left",   vertical="center", wrap_text=True)
_ALIGN_ROTATED = Alignment(
    horizontal="center", vertical="bottom", text_rotation=90, wrap_text=True
)

# Ratings whose text should be white (dark background)
_WHITE_TEXT_RATINGS = {"VH", "VL", "H"}

# ── Public functions ──────────────────────────────────────────────────────────

def write_header_row(
    ws: Worksheet,
    row: int,
    values: list[str],
    start_col: int = 1,
) -> None:
    """
    Write a dark-blue header row with white bold text.

    Args:
        ws: Target worksheet.
        row: 1-based row index.
        values: Column header strings in column order.
        start_col: 1-based column index for the first value.
    """
    for i, v in enumerate(values, start=start_col):
        cell = ws.cell(row=row, column=i, value=v)
        cell.fill      = FILLS["header"]
        cell.font      = _FONT_WHITE_BOLD
        cell.alignment = _ALIGN_CENTER


def write_subheader_row(
    ws: Worksheet,
    row: int,
    values: list[str],
    start_col: int = 1,
) -> None:
    """
    Write a mid-blue subheader row with white bold text.

    Args:
        ws: Target worksheet.
        row: 1-based row index.
        values: Column header strings in column order.
        start_col: 1-based column index for the first value.
    """
    for i, v in enumerate(values, start=start_col):
        cell = ws.cell(row=row, column=i, value=v)
        cell.fill      = FILLS["subheader"]
        cell.font      = _FONT_WHITE_BOLD
        cell.alignment = _ALIGN_CENTER


def write_rotated_header_row(
    ws: Worksheet,
    row: int,
    values: list[str],
    start_col: int = 1,
) -> None:
    """
    Write a dark-blue header row with text rotated 90° — used for wide heatmap columns.

    Args:
        ws: Target worksheet.
        row: 1-based row index.
        values: Column header strings in column order.
        start_col: 1-based column index for the first value.
    """
    for i, v in enumerate(values, start=start_col):
        cell = ws.cell(row=row, column=i, value=v)
        cell.fill      = FILLS["header"]
        cell.font      = _FONT_WHITE_BOLD
        cell.alignment = _ALIGN_ROTATED


def apply_rating_cell(ws: Worksheet, row: int, col: int, rating: str) -> None:
    """
    Write an ENCORE rating value (VH/H/M/L/VL/N) and apply the matching colour fill.

    Unrecognised rating values are written as-is with no styling.

    Args:
        ws: Target worksheet.
        row: 1-based row index.
        col: 1-based column index.
        rating: One of VH / H / M / L / VL / N.
    """
    cell = ws.cell(row=row, column=col, value=rating)
    cell.alignment = _ALIGN_CENTER
    if rating in FILLS:
        cell.fill = FILLS[rating]
        cell.font = _FONT_WHITE if rating in _WHITE_TEXT_RATINGS else _FONT_BLACK


def apply_confidence_cell(ws: Worksheet, row: int, col: int, confidence: str) -> None:
    """
    Write and colour-code a Confidence value (High / Medium / Low).

    Args:
        ws: Target worksheet.
        row: 1-based row index.
        col: 1-based column index.
        confidence: One of High / Medium / Low.
    """
    cell = ws.cell(row=row, column=col, value=confidence)
    cell.alignment = _ALIGN_CENTER
    _CONFIDENCE_MAP = {
        "High":   (FILLS["conf_high"], _FONT_WHITE),
        "Medium": (FILLS["conf_med"],  _FONT_BLACK),
        "Low":    (FILLS["conf_low"],  _FONT_WHITE),
    }
    if confidence in _CONFIDENCE_MAP:
        cell.fill, cell.font = _CONFIDENCE_MAP[confidence]


def apply_existing_code_status_cell(
    ws: Worksheet, row: int, col: int, status: str
) -> None:
    """
    Style the Existing ISIC Code cell based on Claude's validation status.

    Args:
        ws: Target worksheet.
        row: 1-based row index.
        col: 1-based column index.
        status: One of Correct / Incorrect / Plausible but suboptimal / No code provided.
    """
    cell = ws.cell(row=row, column=col)
    cell.alignment = _ALIGN_CENTER
    _STATUS_MAP = {
        "Correct":                    (FILLS["correct"],   _FONT_WHITE),
        "Incorrect":                  (FILLS["incorrect"], _FONT_WHITE),
        "Plausible but suboptimal":   (FILLS["plausible"], _FONT_BLACK),
        "No code provided":           (FILLS["no_code"],   _FONT_BLACK),
    }
    if status in _STATUS_MAP:
        cell.fill, cell.font = _STATUS_MAP[status]


def apply_row_flag(ws: Worksheet, row: int, max_col: int) -> None:
    """
    Apply a light amber background to every cell in a row (flags entities for review).

    Only fills cells that don't already have a more specific fill applied — call this
    before writing individual cell fills so they take precedence.

    Args:
        ws: Target worksheet.
        row: 1-based row index.
        max_col: Total number of columns to shade (1-based, inclusive).
    """
    for c in range(1, max_col + 1):
        ws.cell(row=row, column=c).fill = FILLS["flag_row"]


def apply_summary_score_cell(
    ws: Worksheet, row: int, col: int, score: float, quartile: int
) -> None:
    """
    Write a combined score value and apply quartile-based colour coding.

    Args:
        ws: Target worksheet.
        row: 1-based row index.
        col: 1-based column index.
        score: Numeric score to display.
        quartile: 1 = top (red), 2 = second (amber), 3 = third (light green),
                  4 = bottom (dark green).
    """
    cell = ws.cell(row=row, column=col, value=round(score, 2))
    cell.alignment = _ALIGN_CENTER
    _QUARTILE_MAP = {
        1: (FILLS["q1_red"],    _FONT_WHITE),
        2: (FILLS["q2_amber"],  _FONT_BLACK),
        3: (FILLS["q3_lgreen"], _FONT_BLACK),
        4: (FILLS["q4_dgreen"], _FONT_WHITE),
    }
    if quartile in _QUARTILE_MAP:
        cell.fill, cell.font = _QUARTILE_MAP[quartile]


def freeze_and_fit(
    ws: Worksheet,
    freeze_cell: str,
    col_widths: dict[int, float] | None = None,
    default_width: float = 14.0,
) -> None:
    """
    Apply freeze panes and set column widths across a worksheet.

    Args:
        ws: Target worksheet.
        freeze_cell: Cell reference string to freeze at (e.g. "G3").
        col_widths: Optional mapping of 1-based column index → explicit width.
                    Columns absent from this map receive ``default_width``.
        default_width: Fallback column width for columns not in col_widths.
    """
    ws.freeze_panes = freeze_cell
    max_col = ws.max_column or 1
    for c in range(1, max_col + 1):
        width = (col_widths or {}).get(c, default_width)
        ws.column_dimensions[get_column_letter(c)].width = width


def set_tab_colour(ws: Worksheet, hex_colour: str) -> None:
    """
    Set the tab colour of a worksheet.

    Args:
        ws: Target worksheet.
        hex_colour: 6-character hex colour string without the # prefix (e.g. "1F3864").
    """
    ws.sheet_properties.tabColor = hex_colour


def write_plain_row(
    ws: Worksheet,
    row: int,
    values: list,
    start_col: int = 1,
    align: str = "left",
) -> None:
    """
    Write a plain data row with no special styling.

    Args:
        ws: Target worksheet.
        row: 1-based row index.
        values: Values to write in column order.
        start_col: 1-based column index for the first value.
        align: Horizontal alignment — "left" or "center".
    """
    alignment = _ALIGN_LEFT if align == "left" else _ALIGN_CENTER
    for i, v in enumerate(values, start=start_col):
        cell = ws.cell(row=row, column=i, value=v)
        cell.alignment = alignment
