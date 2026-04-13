"""
Shared input validation for the Nature Risk Assessment Pipeline.

Validation functions raise ValueError or return warning lists rather than
crashing silently — all error messages are written for non-technical analysts.
"""
from __future__ import annotations

import re

import pandas as pd

# ── Schema constants ──────────────────────────────────────────────────────────

REQUIRED_PORTFOLIO_COLUMNS: list[str] = [
    "Entity Name",
    "Type",
    "Description of Activity",
    "Industry/Sector Label",
    "Country",
]

OPTIONAL_PORTFOLIO_COLUMNS: list[str] = [
    "Existing ISIC Code",
    "Latitude",
    "Longitude",
    "Supply Chain Tier",
    "Supply Chain Control",
    "Financial Exposure",
    "Currency",
    "Notes",
]

VALID_ENTITY_TYPES: set[str] = {"Supplier", "Investee", "Physical Asset", "Asset", "Other"}

VALID_SUPPLY_CHAIN_TIERS: set[str] = {"Tier 1", "Tier 2", "Tier N", "Direct"}

VALID_CONTROL_LEVELS: set[str] = {"High", "Medium", "Low"}

# ISIC code: 1–4 consecutive digits only
_ISIC_PATTERN = re.compile(r"^\d{1,4}$")


# ── Column-level validation ───────────────────────────────────────────────────

def validate_portfolio_columns(df: pd.DataFrame) -> None:
    """
    Check that the portfolio DataFrame contains all required columns.

    Args:
        df: Portfolio DataFrame loaded from portfolio.csv.

    Raises:
        ValueError: If any required columns are missing, with a plain-English
                    message that lists the missing columns and the full expected
                    schema so the analyst knows exactly what to fix.
    """
    missing = [c for c in REQUIRED_PORTFOLIO_COLUMNS if c not in df.columns]
    if not missing:
        return

    schema_lines = "\n".join(
        f"  • {c} (required)" for c in REQUIRED_PORTFOLIO_COLUMNS
    ) + "\n" + "\n".join(
        f"  • {c} (optional)" for c in OPTIONAL_PORTFOLIO_COLUMNS
    )

    raise ValueError(
        f"Your portfolio.csv is missing {len(missing)} required column(s):\n"
        + "\n".join(f"  • {c}" for c in missing)
        + f"\n\nFull expected schema:\n{schema_lines}"
        + f"\n\nPlease add the missing columns to your portfolio.csv and try again.\n"
        f"Column names are case-sensitive and must match exactly."
    )


# ── Row-level validation ──────────────────────────────────────────────────────

def validate_portfolio_rows(df: pd.DataFrame) -> list[str]:
    """
    Run row-level validation checks across the entire portfolio DataFrame.

    Checks for: empty required fields, unrecognised entity types,
    invalid Supply Chain Control values (when present).

    Does not raise — returns a list of warning strings so the pipeline can
    log issues and continue rather than stopping on the first bad row.

    Args:
        df: Portfolio DataFrame (must have already passed validate_portfolio_columns).

    Returns:
        List of warning strings. Empty list means all rows are valid.
    """
    warnings: list[str] = []

    for idx, row in df.iterrows():
        row_num  = idx + 2  # Excel row number (1-indexed header + 1)
        name     = str(row.get("Entity Name", "")).strip() or f"Row {row_num}"

        # Check required fields are not blank
        for col in REQUIRED_PORTFOLIO_COLUMNS:
            if col not in df.columns:
                continue  # already caught by validate_portfolio_columns
            val = str(row.get(col, "")).strip()
            if not val:
                warnings.append(
                    f"  Row {row_num} ({name}): '{col}' is blank. This field is required."
                )

        # Check Type is a recognised value
        entity_type = str(row.get("Type", "")).strip()
        if entity_type and entity_type not in VALID_ENTITY_TYPES:
            warnings.append(
                f"  Row {row_num} ({name}): Type='{entity_type}' is not recognised. "
                f"Expected one of: {', '.join(sorted(VALID_ENTITY_TYPES))}."
            )

        # Check Supply Chain Control when provided
        if "Supply Chain Control" in df.columns:
            control = str(row.get("Supply Chain Control", "")).strip()
            if control and control not in VALID_CONTROL_LEVELS:
                warnings.append(
                    f"  Row {row_num} ({name}): Supply Chain Control='{control}' "
                    f"is not recognised. Expected one of: {', '.join(sorted(VALID_CONTROL_LEVELS))}."
                )

    return warnings


# ── Field-level validation ────────────────────────────────────────────────────

def validate_isic_code(code: str | int | None) -> bool:
    """
    Check that a value is a valid ISIC code (1–4 digit numeric string).

    Accepts integer inputs by converting to string first.
    Leading zeros are allowed (e.g. "0111" is valid).

    Args:
        code: The value to validate. May be None, empty string, or numeric.

    Returns:
        True if the value is a valid ISIC code format, False otherwise.
    """
    if code is None:
        return False
    cleaned = str(code).strip()
    return bool(_ISIC_PATTERN.fullmatch(cleaned))


def validate_coordinates(
    lat: float | str | None,
    lon: float | str | None,
) -> tuple[bool, str]:
    """
    Check that latitude and longitude values are within valid geographic ranges.

    Both values must be present together — a lone latitude or longitude is
    considered invalid (the other field is required to form a usable location).

    Args:
        lat: Latitude value. May be None, empty string, float, or numeric string.
        lon: Longitude value. May be None, empty string, float, or numeric string.

    Returns:
        Tuple of (is_valid: bool, error_message: str).
        error_message is an empty string when is_valid is True.
    """
    lat_empty = lat in (None, "", "nan", "NaN")
    lon_empty = lon in (None, "", "nan", "NaN")

    # Both absent — not invalid, just missing (caller decides how to handle)
    if lat_empty and lon_empty:
        return True, ""

    # One present but not the other
    if lat_empty and not lon_empty:
        return False, (
            f"Longitude is provided ('{lon}') but Latitude is missing. "
            f"Both values are required to form a usable location."
        )
    if lon_empty and not lat_empty:
        return False, (
            f"Latitude is provided ('{lat}') but Longitude is missing. "
            f"Both values are required to form a usable location."
        )

    # Both present — parse and range-check
    try:
        lat_f = float(lat)  # type: ignore[arg-type]
        lon_f = float(lon)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return False, (
            f"Coordinates could not be read as numbers. "
            f"Got: Latitude='{lat}', Longitude='{lon}'. "
            f"Please supply decimal degrees (e.g. Latitude=51.5, Longitude=-0.12)."
        )

    if not (-90.0 <= lat_f <= 90.0):
        return False, (
            f"Latitude {lat_f} is outside the valid range (-90 to +90). "
            f"Please check the coordinates for this entity."
        )

    if not (-180.0 <= lon_f <= 180.0):
        return False, (
            f"Longitude {lon_f} is outside the valid range (-180 to +180). "
            f"Please check the coordinates for this entity."
        )

    return True, ""


def validate_financial_exposure(value: Any) -> tuple[bool, str]:
    """
    Check that a Financial Exposure value is a non-negative number (or absent).

    Args:
        value: The Financial Exposure field value. May be None, empty, or numeric.

    Returns:
        Tuple of (is_valid: bool, error_message: str).
    """
    if value in (None, "", "nan", "NaN"):
        return True, ""  # absent is acceptable

    try:
        num = float(value)
    except (TypeError, ValueError):
        return False, (
            f"Financial Exposure '{value}' could not be read as a number. "
            f"Please enter a numeric value (e.g. 500000)."
        )

    if num < 0:
        return False, (
            f"Financial Exposure {num} is negative. "
            f"Please enter a positive value or leave the field blank."
        )

    return True, ""


# ── Type alias for Any to avoid importing typing in callers ───────────────────
from typing import Any  # noqa: E402 — kept at bottom to avoid circular imports
