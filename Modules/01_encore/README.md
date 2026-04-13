# Module 01 — ENCORE Screening

## What this module does

Module 01 takes your portfolio of entities (suppliers, investees, physical assets) and
produces a colour-coded Excel heatmap showing how dependent each entity is on nature and
how much pressure each entity places on it.

It does this in two stages:

**Stage 1 — ISIC code mapping**
Each entity needs an ISIC Rev.4 code — a standard industry classification that ENCORE uses
as its lookup key. You may already have codes for some entities. For those you do, the
module checks whether the code is correct. For those you don't, it suggests the best-fit code.
Claude does the initial coding; you review and approve before the ratings are applied.

**Stage 2 — ENCORE rating mapping**
Once codes are approved, the module looks up each entity in the ENCORE database and pulls
its ratings across 25 ecosystem service dependency dimensions (e.g. surface water, pollination,
climate regulation) and 13 environmental pressure dimensions (e.g. GHG emissions, water use,
land-use change). It scores and ranks all entities and produces the output Excel file.

---

## How to run

Open a terminal and run:
```
python modules/01_encore/run.py
```

You can run this from any directory — the script sets the working directory automatically.
The terminal will guide you through every step that requires your input.

---

## What you need before running

1. **Your portfolio file** — must be named exactly `portfolio.csv` and placed in `data/input/`

   A reference template is already there: `data/input/portfolio_template.csv`

   **To prepare your portfolio file:**
   - Make a copy of `portfolio_template.csv` in the same folder
   - Rename the copy to `portfolio.csv`
   - Delete the three example rows and replace with your own entities
   - Save as CSV

   The file the pipeline reads is always `data/input/portfolio.csv` — this name is fixed.
   Do not rename it. The template file (`portfolio_template.csv`) is just for reference
   and is ignored by the pipeline.

   Required columns: Entity Name, Type, Description of Activity, Industry/Sector Label, Country.
   All other columns are optional but include them if you have the data.

2. **The ENCORE data files** at `data/encore/`
   — `06. Dependency mat ratings.csv`
   — `07. Pressure mat ratings.csv`
   — These should already be in place. If either is missing the module will tell you exactly
     what is expected and where to put it.

3. **Claude access** at [claude.ai](https://claude.ai) or via Claude Enterprise
   — You will be asked to copy a prompt into Claude and paste the response back.
   — No API key or technical setup is needed.

---

## What happens when you run it — step by step

### Stage 1: ISIC code mapping

**The pipeline does:**
1. Loads and checks your portfolio.csv for missing required columns or blank fields.
   Any issues are printed as warnings — they do not stop the run, but you should fix them.
2. Generates a prompt containing your portfolio entities and the full ENCORE ISIC reference list.
   If you have more than 20 entities, it splits into batches of 20 automatically.
3. Saves the prompt to a file: `output/{run}/prompts/01_isic_mapping_prompt.txt`

**You do (repeated once per batch if >20 entities):**
1. Open the prompt file shown in the terminal.
2. Copy its entire contents and paste into Claude at claude.ai.
3. Copy Claude's full response (the JSON array it returns).
4. Open the response file shown in the terminal: `output/{run}/responses/01_isic_mapping_prompt_response.txt`
5. Paste Claude's response into that file, replacing the comment line at the top.
6. Save the file, then press Enter in the terminal.

**The pipeline does:**
- Reads and validates Claude's response. If something looks wrong it will tell you what to fix
  and ask you to update the response file and try again (up to 3 attempts).
- Writes the review file: `output/{run}/review_for_approval.xlsx`
- Pauses and asks you to review it.

**You do (ISIC code review — the main analyst checkpoint):**
1. Open `output/{run}/review_for_approval.xlsx`.
2. Go to the **"ISIC Mapping Review"** tab.
3. Read the **"Suggested ISIC Code"** and **"Reasoning"** columns for each entity.
4. If you agree with the suggestion, leave the **"Final ISIC Code"** column as-is.
5. If you disagree, type your preferred ISIC code into the **"Final ISIC Code"** column.
   — The column is colour-coded: dark green = Claude is confident, amber = moderate confidence,
     red = low confidence or flagged for review. Pay particular attention to red/amber rows.
   — To look up codes: https://unstats.un.org/unsd/classifications/Econ/isic
6. You can add any notes in the **"Analyst Notes"** column.
7. **Do not edit any other column and do not add or remove rows.**
8. Save the file.
9. Return to the terminal and press Enter.

---

### Stage 2: ENCORE rating mapping

No analyst input is needed for this stage. The pipeline:
1. Takes the approved ISIC codes from your review.
2. Looks up each entity in the ENCORE dependency and pressure rating matrices.
3. Scores each entity across all 38 dimensions.
4. Writes the final output: `output/{run}/01_ENCORE_output.xlsx`

---

## Output files

### `review_for_approval.xlsx` — ISIC code review file
Produced after Stage 1. Used for your review and then kept as an audit trail.

| Tab | Contents |
|-----|----------|
| Instructions | Plain-language guidance for completing the review |
| ISIC Mapping Review | One row per entity — all Claude's reasoning, confidence, flags, and the Final ISIC Code column you edit |

### `01_ENCORE_output.xlsx` — final ENCORE heatmap
Produced after Stage 2. This is the primary deliverable from Module 01.

| Tab | Contents |
|-----|----------|
| ISIC Mapping Review | Full copy of your completed review tab — kept for audit trail |
| Dependencies | Colour-coded heatmap: rows = entities, columns = 25 ecosystem service dimensions |
| Pressures | Colour-coded heatmap: rows = entities, columns = 13 environmental pressure dimensions |
| Summary | All entities ranked by combined nature-risk score; colour-coded by quartile |
| ENCORE Reference | Raw ENCORE data tables — for reference and audit |
| Legend | Colour coding key and methodology notes |

**Colour coding on the heatmaps:**

| Colour | Rating | Meaning |
|--------|--------|---------|
| Dark red | VH | Very High dependency / pressure |
| Red | H | High |
| Amber | M | Medium |
| Green | L | Low |
| Dark green | VL | Very Low |
| Grey | N | No dependency / not applicable |

---

## If something goes wrong

**"Portfolio file not found"**
Place your `portfolio.csv` in the `data/input/` folder. A template is already there.

**"Missing required columns"**
Open your portfolio.csv and check the column headers match exactly — including
capitalisation and spacing. Required headers are listed in the error message.

**"ENCORE file not found"**
The ENCORE CSV files are missing from `data/encore/`. The error message shows the exact
filename expected. Contact your pipeline administrator if you do not have these files.

**Claude returns an error or the response doesn't validate**
The terminal will tell you what is wrong with Claude's response and ask you to try again.
Common fixes:
- Make sure you copied Claude's *entire* response, including the opening `[` and closing `]`
- If Claude wrapped the response in a code block (```json ... ```), paste the whole thing
  including the fences — the pipeline strips them automatically
- If Claude returned a different format than expected, go back into the chat, tell Claude
  what went wrong, and ask it to correct the JSON

**The module crashes halfway through and you need to resume**
Re-run the module. If you have already completed the ISIC code review, the pipeline will
detect your existing review file and offer to skip straight to Stage 2 without re-running Claude.
Type `YES` only if you want to redo the Claude step from scratch.

**An entity shows as "UNMATCHED" in the output**
This means no ENCORE rating row could be found for its approved ISIC code, even with prefix
fallback. Check that the Final ISIC Code in the review file is a valid 4-digit code that exists
in the ENCORE data. If in doubt, try a higher-level code (e.g. change `0111` to `011` or `01`).

---

## A note on ISIC codes

ENCORE uses ISIC Rev.4 codes as its sole lookup key. The accuracy of the ISIC mapping
directly determines the quality of all dependency and pressure ratings. A misclassified entity
will receive the wrong ratings across all 38 dimensions, invalidating the assessment for that entity.

Common pitfalls to watch for during your review:
- **Holding companies** — Claude should map these to the primary operating subsidiary's sector,
  not to ISIC 6420 (Holding company activities). Check the reasoning column.
- **Retailers vs manufacturers** — A food retailer (ISIC 4711) has very different ENCORE ratings
  than a food manufacturer (ISIC 1010–1089). Check whether an entity sells or produces.
- **Construction vs real estate** — Construction (ISIC 41–43) has higher nature impact than
  property management (ISIC 68). Look for "builds" vs "manages / leases".
- **Agriculture sub-sectors** — There are many granular codes under ISIC 01. Claude should
  pick the most specific one available (e.g. 0126 for palm oil, not just 0100).
