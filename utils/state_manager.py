"""
Pipeline state read/write utilities.

All pipeline state access must go through this module.
Never read or write pipeline_state.json directly in module code.
"""
from __future__ import annotations

import json
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any

# State file location relative to project root
_STATE_PATH = Path("state") / "pipeline_state.json"


# ── Internal helpers ──────────────────────────────────────────────────────────

def _empty_state(portfolio_filename: str = "") -> dict:
    """Return a fresh pipeline state dict with all required top-level keys."""
    return {
        "run_metadata": {
            "run_id":             _new_run_id(),
            "created_at":         datetime.now().isoformat(),
            "portfolio_filename": portfolio_filename,
        },
        "entities":          [],
        "completed_modules": [],
        "data_gaps":         [],
    }


def _new_run_id() -> str:
    """Generate a run ID: timestamp + short UUID hex."""
    return datetime.now().strftime("%Y%m%d_%H%M%S") + "_" + uuid.uuid4().hex[:6]


# ── Core read/write ───────────────────────────────────────────────────────────

def load_state() -> dict:
    """
    Load the pipeline state from disk.

    Returns an empty default state (not saved) if the state file does not
    yet exist — Module 01 is responsible for initialising it via
    initialise_state().

    Returns:
        Pipeline state dict.
    """
    if not _STATE_PATH.exists():
        return _empty_state()
    with _STATE_PATH.open("r", encoding="utf-8") as f:
        return json.load(f)


def save_state(state: dict) -> None:
    """
    Write the pipeline state to disk.

    Creates the state/ directory if it does not exist yet.

    Args:
        state: Pipeline state dict to persist.
    """
    _STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
    with _STATE_PATH.open("w", encoding="utf-8") as f:
        json.dump(state, f, indent=2, ensure_ascii=False)


# ── Initialisation ────────────────────────────────────────────────────────────

def initialise_state(portfolio_filename: str, entities: list[dict]) -> dict:
    """
    Create a fresh pipeline state bootstrapped from the portfolio CSV.

    Called only by Module 01 at the very start of a pipeline run.
    Overwrites any existing state file.

    Each entity dict must contain at minimum:
        entity_name, type, description, sector_label, country

    Args:
        portfolio_filename: Basename of the portfolio CSV (for audit trail).
        entities: List of entity dicts — one per portfolio row.

    Returns:
        The newly created state dict (already saved to disk).
    """
    state = _empty_state(portfolio_filename)
    state["entities"] = entities
    save_state(state)
    return state


# ── Entity operations ─────────────────────────────────────────────────────────

def get_entity(entity_name: str, state: dict | None = None) -> dict:
    """
    Retrieve a single entity dict from the pipeline state by name.

    Args:
        entity_name: Must match the entity's ``entity_name`` field exactly.
        state: Optional pre-loaded state dict (avoids a redundant disk read).

    Returns:
        Entity dict.

    Raises:
        KeyError: If no entity with the given name is found.
    """
    s = state if state is not None else load_state()
    for entity in s["entities"]:
        if entity.get("entity_name") == entity_name:
            return entity
    raise KeyError(
        f"Entity '{entity_name}' was not found in the pipeline state.\n"
        f"Check that the name matches the portfolio CSV exactly (case-sensitive)."
    )


def get_all_entities(state: dict | None = None) -> list[dict]:
    """
    Return all entity dicts from the pipeline state.

    Args:
        state: Optional pre-loaded state dict.

    Returns:
        List of entity dicts (may be empty if state has not been initialised).
    """
    s = state if state is not None else load_state()
    return s.get("entities", [])


def update_entity(
    entity_name: str,
    key: str,
    value: Any,
    state: dict | None = None,
) -> dict:
    """
    Update a single key for a named entity and save back to disk.

    Loads state from disk if not provided. Use the returned state dict for
    subsequent calls in the same function to avoid repeated disk reads.

    Args:
        entity_name: Must match the entity's ``entity_name`` field exactly.
        key: The field name to create or overwrite.
        value: The new value for the field.
        state: Optional pre-loaded state dict.

    Returns:
        Updated state dict (already saved to disk).

    Raises:
        KeyError: If no entity with the given name is found.
    """
    s = state if state is not None else load_state()
    for entity in s["entities"]:
        if entity.get("entity_name") == entity_name:
            entity[key] = value
            save_state(s)
            return s
    raise KeyError(
        f"Entity '{entity_name}' was not found in the pipeline state.\n"
        f"Check that the name matches the portfolio CSV exactly (case-sensitive)."
    )


def update_entity_bulk(
    entity_name: str,
    updates: dict[str, Any],
    state: dict | None = None,
) -> dict:
    """
    Update multiple keys for a named entity in a single disk write.

    More efficient than calling update_entity() repeatedly when several
    fields need updating at once (e.g. writing all ENCORE rating results).

    Args:
        entity_name: Must match the entity's ``entity_name`` field exactly.
        updates: Dict of field_name → new_value pairs.
        state: Optional pre-loaded state dict.

    Returns:
        Updated state dict (already saved to disk).

    Raises:
        KeyError: If no entity with the given name is found.
    """
    s = state if state is not None else load_state()
    for entity in s["entities"]:
        if entity.get("entity_name") == entity_name:
            entity.update(updates)
            save_state(s)
            return s
    raise KeyError(
        f"Entity '{entity_name}' was not found in the pipeline state.\n"
        f"Check that the name matches the portfolio CSV exactly (case-sensitive)."
    )


# ── Module completion tracking ────────────────────────────────────────────────

def get_completed_modules(state: dict | None = None) -> list[str]:
    """
    Return the list of module IDs that have run successfully.

    Args:
        state: Optional pre-loaded state dict.

    Returns:
        List of module ID strings, e.g. ["01", "02"].
    """
    s = state if state is not None else load_state()
    return s.get("completed_modules", [])


def mark_module_complete(module_id: str, state: dict | None = None) -> dict:
    """
    Record a module as having completed successfully.

    Idempotent — safe to call multiple times with the same module_id.

    Args:
        module_id: Module identifier string, e.g. "01".
        state: Optional pre-loaded state dict.

    Returns:
        Updated state dict (already saved to disk).
    """
    s = state if state is not None else load_state()
    if module_id not in s.setdefault("completed_modules", []):
        s["completed_modules"].append(module_id)
        save_state(s)
    return s


# ── Data gap logging ──────────────────────────────────────────────────────────

def log_data_gap(
    module_id: str,
    entity_name: str,
    description: str,
    state: dict | None = None,
) -> dict:
    """
    Record a data gap for inclusion in the Module 08 summary report.

    Data gaps are issues where input data is missing or insufficient —
    e.g. no coordinates for a site, no financial exposure data, an entity
    that could not be matched to ENCORE.

    Args:
        module_id: The module where the gap was detected, e.g. "01".
        entity_name: Entity the gap applies to. Pass an empty string ""
                     for pipeline-wide gaps not tied to a specific entity.
        description: Plain-English explanation of what is missing and
                     why it matters for the assessment.
        state: Optional pre-loaded state dict.

    Returns:
        Updated state dict (already saved to disk).
    """
    s = state if state is not None else load_state()
    s.setdefault("data_gaps", []).append({
        "module_id":   module_id,
        "entity_name": entity_name,
        "description": description,
        "logged_at":   datetime.now().isoformat(),
    })
    save_state(s)
    return s


# ── Run metadata ──────────────────────────────────────────────────────────────

def get_run_id(state: dict | None = None) -> str:
    """
    Return the current run ID from the pipeline state.

    Args:
        state: Optional pre-loaded state dict.

    Returns:
        Run ID string (e.g. "20250110_143022_a3f1b2").
    """
    s = state if state is not None else load_state()
    return s.get("run_metadata", {}).get("run_id", "unknown_run")


def get_run_output_dir(base_output_dir: Path, state: dict | None = None) -> Path:
    """
    Return the timestamped output directory path for the current run.

    Creates the directory if it does not exist.

    Args:
        base_output_dir: Root output directory (e.g. Path("output")).
        state: Optional pre-loaded state dict.

    Returns:
        Path to the run-specific output directory.
    """
    run_id  = get_run_id(state)
    run_dir = base_output_dir / run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    return run_dir
