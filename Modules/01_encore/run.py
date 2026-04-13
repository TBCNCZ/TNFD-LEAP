"""
Run Module 01 — ENCORE Screening.

Usage (from anywhere — the script sets the working directory automatically):
    python modules/01_encore/run.py

What this does:
  1. Creates a timestamped output folder under output/
  2. Runs ISIC code mapping (Stage 1) — pauses for Claude input and analyst review
  3. Runs ENCORE rating mapping (Stage 2) — automated
  4. Writes output/YYYYMMDD_HHMMSS/01_ENCORE_output.xlsx
"""
from __future__ import annotations

import io
import os
import sys
from datetime import datetime
from pathlib import Path

# Force UTF-8 output so Unicode characters (→, ✓, ⚠, —) render correctly on Windows
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8")

# ── Path setup ────────────────────────────────────────────────────────────────
_THIS_DIR = Path(__file__).resolve().parent   # modules/01_encore/
_ROOT     = _THIS_DIR.parents[1]              # project root

# Change to project root so all relative paths (data/, state/, output/) resolve correctly
os.chdir(_ROOT)

# Make project root importable (for utils/) and module dir importable (for encore_screening)
for p in (str(_ROOT), str(_THIS_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

from encore_screening import run  # noqa: E402 — must come after path setup


# ── Entry point ───────────────────────────────────────────────────────────────

def main() -> None:
    run_id        = datetime.now().strftime("%Y%m%d_%H%M%S")
    run_output_dir = _ROOT / "output" / run_id
    run_output_dir.mkdir(parents=True, exist_ok=True)

    print(f"\nRun ID:     {run_id}")
    print(f"Output dir: {run_output_dir}")

    try:
        run(run_output_dir)

        print("\n" + "=" * 60)
        print("Module 01 finished successfully.")
        print("=" * 60)
        print(f"\nOutput files:")
        print(f"  {run_output_dir / 'review_for_approval.xlsx'}")
        print(f"  {run_output_dir / '01_ENCORE_output.xlsx'}")
        print(f"\nPipeline state updated: state/pipeline_state.json")

    except FileNotFoundError as e:
        print(f"\nERROR — a required file was not found:\n{e}")
        sys.exit(1)
    except ValueError as e:
        print(f"\nERROR — there is a problem with the input data:\n{e}")
        sys.exit(1)
    except RuntimeError as e:
        print(f"\nERROR — something went wrong during the run:\n{e}")
        sys.exit(1)
    except KeyboardInterrupt:
        print("\n\nRun cancelled by user.")
        sys.exit(0)
    except Exception as e:
        print(f"\nUnexpected error: {e}")
        print("Please report this to your pipeline administrator.")
        raise


if __name__ == "__main__":
    main()
