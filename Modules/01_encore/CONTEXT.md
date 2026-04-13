# Domain Context — ENCORE & ISIC Codes

## What is ENCORE?
ENCORE (Exploring Natural Capital Opportunities, Risks and Exposure) is a tool developed
by UNEP-WCMC, UNEP FI and Global Canopy. It rates how much each economic sector depends
on and impacts nature, using qualitative ratings:

| Rating | Label |
|--------|-------|
| VH | Very High |
| H | High |
| M | Medium |
| L | Low |
| VL | Very Low |
| N | No dependency / not applicable |

Ratings are organised by ISIC Rev.4 code. ENCORE covers 271 sub-sectors across 25
ecosystem service dependencies and 13 pressure drivers.

## Why ISIC code accuracy matters
The ISIC code is the sole lookup key for ENCORE ratings. A wrong code produces wrong
nature-risk ratings across all 38 dimensions — invalidating the entire assessment for
that entity. This is why the validation step requires both Claude reasoning and human
analyst sign-off before ratings are applied.

## ISIC code structure
```
Section   : 1 letter    e.g. A = Agriculture, forestry and fishing
Division  : 2 digits    e.g. 01 = Crop and animal production
Group     : 3 digits    e.g. 011 = Growing of non-perennial crops
Class     : 4 digits    e.g. 0111 = Growing of cereals (other than rice)
```
ENCORE uses the most granular level available. The `ISIC level used for analysis` column
in the ENCORE CSVs indicates whether ratings were assigned at Class, Group, Division or
Section level for each row. Always prefer the most granular match.

## Common mapping pitfalls

**Holding companies**
Often mapped to ISIC 6420 (Activities of holding companies) by default — but for nature
risk purposes, map to the primary operating subsidiary's sector instead. Use description
and sector label to determine primary activity.

**Diversified manufacturers**
Map to the primary product line by revenue, not the most nature-intensive activity,
unless the assessment scope specifies otherwise. Note the choice in reasoning field.

**Retailers vs manufacturers**
A company that sells food (ISIC 47 — Retail trade) has very different ENCORE ratings
than one that produces it (ISIC 10–11 — Food manufacturing). Distinguish carefully using
the description field.

**Construction vs real estate**
Construction (ISIC 41–43) has higher nature impact ratings than real estate management
(ISIC 68). Look for keywords: "builds / develops / constructs" vs "manages / leases / owns".

**IT services vs hardware**
Software and IT services (ISIC 62) has significantly lower ENCORE ratings than hardware
manufacturing (ISIC 26). "Technology company" is not sufficient — check what they make or do.

**Agriculture sub-sectors**
ISIC 01 has many sub-classes with meaningfully different ratings (e.g. 0111 cereals vs
0119 other non-perennial crops vs 0121 grapes). Use the description to get to the right class.

---

## Portfolio CSV schema

| Column | Required | Description |
|--------|----------|-------------|
| `Entity Name` | ✅ | Full legal or common name |
| `Type` | ✅ | `Supplier` / `Investee` / `Physical Asset` / `Other` |
| `Description of Activity` | ✅ | Free text — what the entity does |
| `Industry/Sector Label` | ✅ | Analyst's own sector label |
| `Country` | ✅ | Country of primary operations |
| `Existing ISIC Code` | ⚠️ Optional | 4-digit ISIC code if known |
| `Latitude` | ⚠️ Optional | GPS latitude |
| `Longitude` | ⚠️ Optional | GPS longitude |
| `Supply Chain Tier` | ⚠️ Optional | `Tier 1` / `Tier 2` / `Tier N` / `Direct` |
| `Supply Chain Control` | ⚠️ Optional | `High` / `Medium` / `Low` |
| `Financial Exposure` | ⚠️ Optional | Numeric value |
| `Currency` | ⚠️ Optional | ISO currency code e.g. `GBP` |
| `Notes` | ⚠️ Optional | Free text |

---

## Claude JSON response schema — ISIC mapping

Each entity in the response array must match this schema exactly:

```json
{
  "entity_name": "string — must match input exactly",
  "suggested_isic_code": "string — 4-digit code from ENCORE ISIC list",
  "suggested_isic_label": "string — ISIC Class description for suggested code",
  "confidence": "High | Medium | Low",
  "existing_code_status": "Correct | Incorrect | No code provided | Plausible but suboptimal",
  "flag_for_review": true,
  "flag_reason": "string — why flagged, or empty string if not flagged",
  "reasoning": "string — 2-3 sentences explaining the recommendation",
  "alternative_code": "string — second-best code if relevant, else empty string",
  "alternative_label": "string — label for alternative, else empty string",
  "primary_activity_used": "string — which activity the coding is based on"
}
```

Validation rules:
- `suggested_isic_code` must exist in the ENCORE ISIC reference list
- `confidence` must be exactly one of: `High`, `Medium`, `Low`
- `existing_code_status` must be exactly one of the four permitted values
- `flag_for_review` must be `true` if confidence is `Low` or existing code is `Incorrect`
- `entity_name` must match the input entity name exactly (used for joining)

---

## Review Excel file specification

### Tab: "Instructions"
Plain-language instructions for the analyst:
- What to do: review Suggested ISIC Code, edit Final ISIC Code column only, save, return to script
- Which column to edit: "Final ISIC Code" only — do not change any other column
- How to look up ISIC codes if needed: https://unstats.un.org/unsd/classifications/Econ/isic
- Colour coding legend (see below)
- Warning: do not add or remove rows

### Tab: "ISIC Mapping Review"
One row per entity. Columns in order:

| # | Column | Editable? | Notes |
|---|--------|-----------|-------|
| 1 | Entity Name | ❌ | From portfolio |
| 2 | Type | ❌ | From portfolio |
| 3 | Description of Activity | ❌ | From portfolio |
| 4 | Industry/Sector Label | ❌ | From portfolio |
| 5 | Existing ISIC Code | ❌ | From portfolio; colour-coded by status |
| 6 | Existing Code Status | ❌ | Claude's assessment |
| 7 | Suggested ISIC Code | ❌ | Claude's recommendation |
| 8 | Suggested ISIC Label | ❌ | ISIC Class description |
| 9 | Confidence | ❌ | High / Medium / Low — colour-coded |
| 10 | Flag for Review | ❌ | TRUE/FALSE |
| 11 | Flag Reason | ❌ | Claude's explanation if flagged |
| 12 | Reasoning | ❌ | Claude's 2-3 sentence justification |
| 13 | Alternative Code | ❌ | Second-best code if relevant |
| 14 | Alternative Label | ❌ | Label for alternative |
| 15 | Primary Activity Used | ❌ | Which activity Claude based coding on |
| 16 | **Final ISIC Code** | ✅ | Pre-filled with Suggested ISIC Code — analyst edits |
| 17 | Analyst Notes | ✅ | Free text |

### Colour coding rules for review file

| Condition | Cell | Style |
|-----------|------|-------|
| Confidence = High | Final ISIC Code | Dark green fill, white text |
| Confidence = Medium | Final ISIC Code | Amber fill, black text |
| Confidence = Low | Final ISIC Code | Red fill, white text |
| Flag for Review = TRUE | Entire row | Light amber background |
| Existing Code Status = Correct | Existing ISIC Code | Dark green fill, white text |
| Existing Code Status = Incorrect | Existing ISIC Code | Red fill, white text |
| Existing Code Status = Plausible but suboptimal | Existing ISIC Code | Amber fill, black text |
| Existing Code Status = No code provided | Existing ISIC Code | Grey fill |

---

## ENCORE output file specification

### Tab: "ISIC Mapping Review"
Full copy of the review tab from `review_for_approval.xlsx` including analyst's
Final ISIC Code and Notes columns — for audit trail.

### Tab: "Dependencies"
Colour-coded heatmap. Rows = entities. Columns = 25 ENCORE ecosystem service dimensions.
Header row 1: dimension names (rotated 90°, wrapped).
Columns 1–6: entity metadata (Entity Name, Type, ISIC Code, Country, Notes, ENCORE Match).
Rating cells: colour-coded per ENCORE rating (VH/H/M/L/VL/N).
Freeze panes at G3. Column widths auto-fitted.

### Tab: "Pressures"
Same structure as Dependencies tab but for 13 ENCORE pressure dimensions.

### Tab: "Summary"
One row per entity, sorted by Combined Score descending. Columns:
Entity Name, Type, Country, ISIC Code, Dependency Score, Pressure Score,
Combined Score, Top Dependency (dimension name), Top Pressure (dimension name).
Combined Score column colour-coded: top quartile red, second amber, third light green,
bottom dark green.

### Tab: "ENCORE Reference"
Full raw ENCORE dependency ratings table followed by full pressure ratings table.
No styling — plain data for audit trail.

### Tab: "Legend"
Colour coding reference. Rating scale explanation. Methodology notes.
Link to ENCORE documentation: https://encorenature.org/en
