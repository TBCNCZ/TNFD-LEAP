# CLAUDE.md — Nature Risk Assessment Pipeline

## What this project is

This is a **nature risk assessment pipeline** for sustainability analysts. It screens a portfolio
of suppliers, investees and physical assets for nature-related risks and opportunities, following
the TNFD LEAP framework and ENCORE methodology.

Primary users are **sustainability analysts with no coding background**. All interaction with
the pipeline happens via Excel/PowerPoint input and output files, and a single launcher script.
There are no command-line arguments, no config files to edit, and no Python knowledge required
to operate the pipeline once built.

Claude Code's job is to build and maintain tools that are robust, clearly documented, and
require zero technical knowledge to operate. When in doubt, optimise for analyst usability
over code elegance.

---

## Pipeline overview

Eight sequential modules. Each module runs independently, produces its own Excel output, and
writes enriched data to a shared pipeline state file for downstream modules to consume.

```
data/input/portfolio.csv
      │
      ▼
Module 01 — ENCORE Screening          → 01_ENCORE_output.xlsx
      │
      ▼
Module 02 — SBTN HIC Screening        → 02_SBTN_HIC_output.xlsx
      │
      ▼
Module 03 — Location Proximity        → 03_location_proximity_output.xlsx
      │
      ▼
Module 04 — BRISK Assessment          → 04_BRISK_output.xlsx
      │
      ▼
Module 05 — Prioritisation            → 05_prioritisation_output.xlsx
      │
      ├──────────────────────┐
      ▼                      ▼
Module 06 — Factsheets     Module 07 — Risk Register
→ 06_commodity_            → 07_risk_register_
  factsheets_output.xlsx     output.xlsx
      │                      │
      └──────────┬───────────┘
                 ▼
Module 08 — Summary Report
→ 08_summary_report_output.xlsx
→ 08_summary_report_output.pptx
```

---

## Project structure

```
nature-risk-pipeline/
│
├── CLAUDE.md                          ← this file
├── README.md                          ← analyst setup & usage guide (plain English)
├── run_pipeline.py                    ← analyst-facing launcher
├── requirements.txt
├── .env.example                       ← ANTHROPIC_API_KEY template
│
├── data/
│   ├── input/
│   │   └── portfolio.csv              ← analyst's portfolio input
│   ├── encore/
│   │   ├── 06. Dependency mat ratings.csv
│   │   └── 07. Pressure mat ratings.csv
│   ├── sbtn/
│   │   └── sbtn_hic_list.csv          ← SBTN High Impact Commodity list
│   ├── ibat/                          ← IBAT API cache or static WDPA/KBA exports
│   └── reference/
│       └── isic_rev4_full.csv         ← full ISIC Rev.4 classification list
│
├── modules/
│   ├── 01_encore/
│   │   ├── CLAUDE.md
│   │   ├── CONTEXT.md
│   │   ├── encore_screening.py
│   │   └── prompts.py
│   ├── 02_sbtn/
│   │   ├── CLAUDE.md
│   │   ├── CONTEXT.md
│   │   └── sbtn_screening.py
│   ├── 03_location/
│   │   ├── CLAUDE.md
│   │   ├── CONTEXT.md
│   │   └── location_proximity.py
│   ├── 04_brisk/
│   │   ├── CLAUDE.md
│   │   ├── CONTEXT.md
│   │   └── brisk_assessment.py
│   ├── 05_prioritisation/
│   │   ├── CLAUDE.md
│   │   ├── CONTEXT.md
│   │   └── prioritisation.py
│   ├── 06_factsheets/
│   │   ├── CLAUDE.md                  ← ⚠ TO BE COMPLETED
│   │   ├── CONTEXT.md                 ← ⚠ TO BE COMPLETED
│   │   └── factsheets.py
│   ├── 07_risk_register/
│   │   ├── CLAUDE.md                  ← ⚠ TO BE COMPLETED
│   │   ├── CONTEXT.md                 ← ⚠ TO BE COMPLETED
│   │   └── risk_register.py
│   └── 08_summary/
│       ├── CLAUDE.md                  ← ⚠ TO BE COMPLETED
│       ├── CONTEXT.md                 ← ⚠ TO BE COMPLETED
│       └── summary_report.py
│
├── utils/
│   ├── excel_helpers.py               ← shared openpyxl styles, cell writers, colour maps
│   ├── encore_loader.py               ← ENCORE CSV loading & ISIC matching
│   ├── state_manager.py               ← pipeline state read/write
│   ├── claude_client.py               ← Anthropic API client, retry logic
│   └── validators.py                  ← shared input validation
│
├── state/
│   └── pipeline_state.json            ← auto-generated; shared data between modules
│
└── output/
    └── YYYY-MM-DD_HHMMSS/             ← timestamped folder created per run
        ├── 01_ENCORE_output.xlsx
        ├── 02_SBTN_HIC_output.xlsx
        └── ...
```

---

## Portfolio CSV schema

This is the single input file analysts prepare. All modules read from pipeline state after
Module 01 has validated and enriched it.

| Column | Required | Description |
|--------|----------|-------------|
| `Entity Name` | ✅ | Full legal or common name |
| `Type` | ✅ | `Supplier` / `Investee` / `Physical Asset` / `Other` |
| `Description of Activity` | ✅ | Free text — what the entity does |
| `Industry/Sector Label` | ✅ | Analyst's own sector label |
| `Country` | ✅ | Country of primary operations |
| `Existing ISIC Code` | ⚠️ Optional | 4-digit ISIC code if known |
| `Latitude` | ⚠️ Optional | GPS latitude — required for M03/M04 |
| `Longitude` | ⚠️ Optional | GPS longitude — required for M03/M04 |
| `Supply Chain Tier` | ⚠️ Optional | `Tier 1` / `Tier 2` / `Tier N` / `Direct` |
| `Supply Chain Control` | ⚠️ Optional | `High` / `Medium` / `Low` |
| `Financial Exposure` | ⚠️ Optional | Numeric value |
| `Currency` | ⚠️ Optional | ISO currency code (e.g. `GBP`, `USD`) |
| `Notes` | ⚠️ Optional | Free text |

---

## Pipeline state

`state/pipeline_state.json` is the backbone of the pipeline. It is created by Module 01
and updated by each subsequent module. It contains:

- `run_metadata` — timestamp, portfolio filename, run ID
- `entities` — array of entity objects, each enriched progressively by each module
- `completed_modules` — list of modules that have run successfully (enables resume on failure)
- `data_gaps` — log of missing data flagged across modules (fed into M08 summary)

**Rules:**
- Every module reads its inputs from state, not directly from `portfolio.csv`
  (exception: Module 01, which bootstraps from `portfolio.csv`)
- Every module writes its outputs back to state before exiting
- State is never overwritten wholesale — modules update only their own keys
- `state_manager.py` handles all reads and writes — never manipulate the JSON directly
  in module code

---

## Analyst checkpoints

Several modules pause for analyst review before continuing. The pattern is always:

1. Module writes output Excel with a clearly labelled editable column
2. Script prints a plain-English message: what to do, which file to open, which column to fill
3. Script waits: `input("Press Enter when done...")`
4. Script reads back the analyst's inputs from the saved file
5. Pipeline continues

Modules with analyst checkpoints: **01** (ISIC code review), **02** (HIC confirmation),
**05** (priority tier assignment), **06** (commodity selection + content review),
**07** (risk register review), **08** (narrative review)

---

## Launcher: `run_pipeline.py`

The only file analysts interact with directly. Must:

- Require no arguments — just `python run_pipeline.py`
- Display a clear menu:
  ```
  Nature Risk Assessment Pipeline
  ================================
  1. Run full pipeline (all modules)
  2. Run single module
  3. Resume from last completed module
  4. View current run status
  5. Exit
  ```
- Create a timestamped output folder at the start of each run
- Print clear progress messages throughout: which module is running, what it is doing,
  when analyst action is needed
- Never crash silently — all errors must print a plain-English explanation and recovery instruction
- On completion, print a summary of outputs generated and their file paths

---

## Module specifications

### Module 01 — ENCORE Screening
**Two sub-steps, one analyst checkpoint between them.**

**Sub-step 1: ISIC code mapping**
- Load `portfolio.csv` and validate required columns
- Load ENCORE CSVs → extract deduplicated ISIC reference list
- For each entity: call Claude API to validate existing ISIC code or suggest one
  - Existing code: validate against entity name/description; flag if wrong or suboptimal
  - No code: suggest best-fit from ENCORE ISIC list; web search enabled for ambiguous entities
  - Response always in structured JSON (see `modules/01_encore/prompts.py`)
  - Confidence: High / Medium / Low; always suggest a code even if Low confidence
- Write `review_for_approval.xlsx` — one row per entity, pre-filled "Final ISIC Code" column
- **Analyst checkpoint** — analyst reviews, edits Final ISIC Code where needed, saves, presses Enter
- Read back approved codes → write to state

**Sub-step 2: ENCORE rating mapping**
- Match approved ISIC codes to ENCORE dependency and pressure rating CSVs
- Score each entity across all 25 dependency and 13 pressure dimensions
- Write `01_ENCORE_output.xlsx`:
  - Tab: ISIC Mapping Review (full Claude reasoning, confidence, flags)
  - Tab: Dependencies heatmap (colour-coded VH/H/M/L/VL/N)
  - Tab: Pressures heatmap (colour-coded)
  - Tab: Summary (entities ranked by combined score)
  - Tab: ENCORE Reference (full raw ENCORE data)

**Key rules:**
- All prompt strings in `prompts.py` — none inline in `encore_screening.py`
- All Excel styling via `utils/excel_helpers.py`
- Retry logic: max 3 retries, exponential backoff (1s, 2s, 4s)
- 1-second delay between API calls
- Never overwrite `review_for_approval.xlsx` if analyst has already filled Final ISIC Code column
  — warn and prompt before overwriting
- Unmatched entities after approval: log warning, mark "UNMATCHED", do not crash

---

### Module 02 — SBTN HIC Screening
**Screens for confirmed High Impact Commodity presence at Tier 1.**

- Load SBTN HIC list from `data/sbtn/sbtn_hic_list.csv`
- For each entity:
  - Direct match: compare ISIC code and sector label against HIC list
  - Supply chain match: Claude API reasons over entity description + sector label to identify
    confirmed Tier 1 supply chain HIC exposure; inferred/potential exposure is NOT flagged —
    confirmed only
- Tier 1 supply chain depth is the explicit default; document as known limitation in
  module CONTEXT.md and in the output Excel methodology tab
- **Analyst checkpoint** — analyst confirms HIC attributions before state is updated
- Write `02_SBTN_HIC_output.xlsx`:
  - Tab: HIC Screening Results (per entity: direct HIC flag, supply chain HIC flag,
    commodity list, confidence, Claude reasoning, analyst confirmation column)
  - Tab: Methodology (scope, limitations, Tier 1 assumption)
  - Tab: SBTN HIC Reference (full HIC list)

---

### Module 03 — Location Proximity Screening
**Maps each entity to sensitive ecological areas.**

- For each entity with coordinates: spatial query against protected area / KBA datasets
- For each entity without coordinates: Claude API estimates location from entity name +
  country; clearly flagged as "Estimated — coordinates recommended"; analyst prompted
  to supply coordinates for flagged entities
- Proximity classification: **Inside / Within 5km / Beyond 5km** (default threshold: 5km)
  - Threshold is configurable — output Excel includes a "Settings" tab where analyst can
    change the threshold value and re-run the module
- Sensitive area types: KBAs, IUCN protected areas (all categories), Ramsar wetlands,
  UNESCO World Heritage Sites, marine protected areas
- Data source: IBAT API **or** static WDPA + KBA exports — configured via `DATA_SOURCE`
  setting in module CLAUDE.md; build both pathways, switch via config
- No analyst checkpoint — automated; analyst reviews output file
- Write `03_location_proximity_output.xlsx`:
  - Tab: Proximity Results (per entity: sensitive area names, types, proximity band,
    coordinates used, coordinate source — actual/estimated, biome classification)
  - Tab: Settings (proximity threshold, data source used)
  - Tab: Flagged Entities (entities with estimated coordinates — prompts for actual data)

---

### Module 04 — BRISK Assessment
**Location-based biodiversity risk using ENCORE BRISK methodology.**

- Combines location sensitivity (from M03) with sector pressure profile (from M01)
- Spatial level: entity level where coordinates exist; country level as fallback; report both
- **Three data pathway options** — build all three, select via config in module CLAUDE.md:
  1. **Downloadable dataset** — static BRISK lookup by location/country + ISIC sector
  2. **Derived** — combine ENCORE pressure ratings (M01) with a spatial biodiversity
     intactness layer (e.g. BII from PREDICTS / MapBiomas)
  3. **API-based** — query ENCORE or third-party service
- No analyst checkpoint — automated
- Write `04_BRISK_output.xlsx`:
  - Tab: BRISK Results (per entity: BRISK score, risk band, location sensitivity score,
    pressure score, spatial level used, data pathway used)
  - Tab: Methodology (which pathway was used, limitations, assumptions)

**⚠ Data pathway to be confirmed** — investigate ENCORE BRISK format before building.
  Document chosen pathway in module CLAUDE.md once confirmed.

---

### Module 05 — Degree of Control & Prioritisation
**Presents three independent scores for analyst-led priority assignment.**

- Calculate three scores per entity, each normalised to 1–5 scale:
  1. **Materiality Score** — aggregated from M01 (ENCORE combined score),
     M02 (HIC presence), M03 (proximity band), M04 (BRISK risk band)
  2. **Exposure Score** — derived from `Financial Exposure` field in portfolio;
     entities without financial exposure data scored as "Unknown" — not zero
  3. **Control Score** — derived from `Supply Chain Control` field (High=5, Medium=3, Low=1);
     entities without control data scored as "Unknown"
- No composite weighting — all three scores displayed independently side by side
- **Analyst checkpoint** — analyst fills in "Priority Tier" column (free text) and
  "Analyst Notes" column; no prescribed tier values, no automation
- Write `05_prioritisation_output.xlsx`:
  - Tab: Prioritisation (all entities, sorted by Materiality Score descending;
    three score columns + sub-component breakdown; Priority Tier column; Analyst Notes column)
  - Tab: Score Methodology (how each of the three scores is calculated)
  - Tab: Degree of Control Guide (explains High / Medium / Low with worked examples
    across Supplier, Investee and Physical Asset entity types; includes guidance on
    how degree of control should inform analyst's priority and action decisions)

---

### Module 06 — Commodity Lifecycle Impact Factsheets
**⚠ PLACEHOLDER — template to be provided before building**

- Analyst selects commodities from HIC list identified in Module 02
- Claude API generates structured factsheet per commodity (web search enabled)
- One tab per commodity in output Excel
- Analyst checkpoint: commodity selection before run; content review after
- Output: `06_commodity_factsheets_output.xlsx`

*Full module CLAUDE.md and CONTEXT.md to be written once analyst provides factsheet template.*

---

### Module 07 — Risk & Opportunities Register
**⚠ PLACEHOLDER — risk register template to be provided before building**

**Confirmed decisions:**
- Coverage: priority entities get detailed entries; all others get summary row
- Metrics: TNFD standard as default + Claude-suggested entity-specific additions
- Actions: operational recommendations; degree of control shapes action type
  (low control → engagement/influence actions; high control → direct operational actions)
- Time horizons: Short (<1 yr) / Medium (1–5 yrs) / Long (>5 yrs)
- Financial materiality: qualitative band — Low / Medium / High / Very High
- Analyst checkpoint: yes — review and edit before finalising
- Output: `07_risk_register_output.xlsx`

*Full module CLAUDE.md and CONTEXT.md to be written once analyst provides risk register template
and confirms risk taxonomy (own template or TNFD risk drivers).*

---

### Module 08 — Summary Report
**⚠ PLACEHOLDER — report structure to be provided before building**

**Confirmed decisions:**
- Output format: Excel + PowerPoint
- Audience: external / disclosure-ready; standalone (no explicit TNFD pillar mapping)
- No portfolio-level aggregate heatmap
- Narrative: Claude API drafts text; analyst reviews and edits
- Analyst checkpoint: yes — narrative review before finalising
- Outputs: `08_summary_report_output.xlsx` + `08_summary_report_output.pptx`

*Full module CLAUDE.md and CONTEXT.md to be written once analyst provides report section template.*

---

## Shared utilities

### `utils/excel_helpers.py`
All openpyxl styling lives here. No module may define its own fills, fonts, borders or
colour maps — import from this file only. Must include:
- Standard colour fills: VH (dark red), H (red), M (amber), L (green), VL (dark green),
  N (grey), header (dark blue), subheader (mid blue)
- `write_header_row()`, `write_subheader_row()`, `apply_rating_cell()` functions
- `freeze_and_fit()` for consistent column sizing and freeze panes
- Rating order map: `{"VH": 5, "H": 4, "M": 3, "L": 2, "VL": 1, "N": 0}`

### `utils/encore_loader.py`
All ENCORE CSV loading and ISIC matching logic lives here. Must include:
- `load_dependency_ratings()` and `load_pressure_ratings()` functions
- `match_isic(code, df)` — exact match first, then progressive prefix fallback
- `get_rating_columns(df)` — returns only rating columns, strips metadata columns

### `utils/state_manager.py`
All pipeline state reads and writes. Must include:
- `load_state()` / `save_state()` functions
- `update_entity(entity_name, key, value)` — updates a single key for a single entity
- `get_completed_modules()` / `mark_module_complete(module_id)`
- `log_data_gap(module_id, entity_name, description)` — feeds M08 data gaps log
- State file: `state/pipeline_state.json`

### `utils/claude_client.py`
Dual-mode Claude client — supports both manual (default) and automated API modes.
Mode is set via `CLAUDE_MODE` in `.env`. Default is `manual`.

**Manual mode (default — `CLAUDE_MODE=manual`):**
- Script generates a fully formatted prompt and writes it to `output/prompts/MODULE_ID_prompt.txt`
- Script prints plain-English instructions to the analyst:
  ```
  ──────────────────────────────────────────────
  ACTION NEEDED — Claude input required
  ──────────────────────────────────────────────
  1. Open: output/prompts/01_isic_mapping_prompt.txt
  2. Copy the full contents and paste into Claude
     at claude.ai
  3. Copy Claude's full response
  4. Paste it below and press Enter twice when done
  ──────────────────────────────────────────────
  ```
- Script reads pasted response from terminal input
- Script validates response is parseable JSON matching expected schema
- If validation fails: print plain-English error, show which fields are missing or
  malformed, and prompt analyst to try again — max 3 attempts before writing error
  to state and continuing

**Batching in manual mode:**
- M01 and M02 batch all entities into a single prompt rather than one per entity
  (portfolio size permitting — split into batches of 20 if >20 entities)
- Each batch prompt instructs Claude to return a JSON array, one object per entity
- Prompt files are self-contained — they include all necessary context
  (ENCORE ISIC list, entity data, response schema, example) so the analyst does not
  need to provide any additional context in the Claude chat

**API mode (`CLAUDE_MODE=api`):**
- Single Anthropic client instance (never instantiate `anthropic.Anthropic()` in module code)
- Supports three API routing options via `CLAUDE_API_ROUTE` in `.env`:
  - `direct` — Anthropic API (`api.anthropic.com`)
  - `bedrock` — AWS Bedrock
  - `vertex` — GCP Vertex AI
- `call_claude(prompt, system_prompt, use_web_search=False)` wrapper handles routing
- Retry logic: max 3 retries, exponential backoff (1s, 2s, 4s)
- Rate limit delay: 1 second between all calls
- On API failure after retries: return structured error object, do not raise
- Model: always `claude-sonnet-4-20250514`
- `max_tokens`: 1000

**Shared across both modes:**
- `generate_prompt(module_id, template, context)` — assembles final prompt from template
  in `modules/XX/prompts.py` and runtime context data; used by both modes
- `validate_response(response_text, schema)` — validates parsed JSON against expected
  schema; returns `(is_valid, parsed_data, error_message)`
- All prompt templates in each module's `prompts.py` — never inline in module code
- Response schema defined alongside each prompt template in `prompts.py`

### `utils/validators.py`
Shared input validation. Must include:
- `validate_portfolio_columns(df)` — checks required columns, raises `ValueError` with
  plain-English message listing missing columns and expected schema
- `validate_isic_code(code)` — checks format (1–4 digit numeric string)
- `validate_coordinates(lat, lon)` — checks numeric range

---

## Coding standards

- **Python 3.10+**
- **File paths**: always `pathlib.Path`, always relative to project root — never hardcoded strings
- **API key**: `ANTHROPIC_API_KEY` loaded from `.env` via `python-dotenv` — never hardcoded
- **Type hints**: on all function signatures
- **Docstrings**: on all public functions — one line summary + params + returns
- **Variable names**: concise but readable — `e` for event, `df` for dataframe,
  `ws` for worksheet, `r`/`c` for row/column indices
- **Error messages**: always plain English — assume a non-technical analyst may read them
- **No inline prompt strings**: all Claude API prompts in `prompts.py` within each module
- **No direct JSON manipulation**: always use `state_manager.py` for state operations
- **No direct openpyxl styling**: always use `utils/excel_helpers.py`
- **Comments**: explain *why*, not *what* — the code explains what

---

## Environment setup

```bash
# 1. Clone repo and install dependencies
pip install -r requirements.txt

# 2. Configure environment
cp .env.example .env
# Edit .env — minimum required settings:
#
#   CLAUDE_MODE=manual          ← default; uses Claude Enterprise via copy/paste
#
# To switch to automated API mode, change to:
#   CLAUDE_MODE=api
#   CLAUDE_API_ROUTE=direct     ← or: bedrock / vertex
#   ANTHROPIC_API_KEY=your_key  ← only needed for CLAUDE_API_ROUTE=direct

# 3. Add data files
# Place portfolio in:        data/input/portfolio.csv
# Place SBTN HIC list in:    data/sbtn/sbtn_hic_list.csv
# ENCORE files already in:   data/encore/

# 4. Run
python run_pipeline.py
```

`.env.example` must document all three API routing options clearly, with comments
explaining when each is appropriate:
```
# ── Claude mode ──────────────────────────────────────────────────
# manual : analyst copies prompts into Claude Enterprise chat (default)
# api    : automated programmatic calls (requires API access)
CLAUDE_MODE=manual

# ── API settings (only needed if CLAUDE_MODE=api) ────────────────
# direct  : Anthropic API directly (requires ANTHROPIC_API_KEY)
# bedrock : AWS Bedrock (uses your AWS credentials)
# vertex  : GCP Vertex AI (uses your GCP credentials)
CLAUDE_API_ROUTE=direct
ANTHROPIC_API_KEY=

# ── Output ───────────────────────────────────────────────────────
# Folder where all run outputs are saved (timestamped subfolders)
OUTPUT_DIR=output
```

`requirements.txt` must include: `anthropic`, `pandas`, `openpyxl`, `python-dotenv`,
`python-pptx` (for M08), and any geospatial libraries required by M03/M04 (to be confirmed).
In manual mode, `anthropic` is still listed as a dependency but not actively used —
this ensures a seamless switch to API mode without any reinstallation.

---

## Outstanding dependencies

The following must be resolved before the relevant modules can be built:

| Item | Blocks | Status |
|------|--------|--------|
| IBAT API access or static WDPA/KBA export files | M03, M04 | ⚠️ To confirm |
| ENCORE BRISK data format | M04 | ⚠️ To investigate |
| SBTN HIC list CSV | M02 | ⚠️ To obtain |
| Risk register template | M07 | ⚠️ Analyst to provide |
| Commodity factsheet template | M06 | ⚠️ Analyst to provide |
| Summary report section structure | M08 | ⚠️ Analyst to provide |
