"""
Prompt templates for Module 01 — ENCORE ISIC Mapping.

All Claude prompt text for Module 01 lives here.
No prompt strings may appear inline in encore_screening.py.

Design note
-----------
Claude is only used to suggest ISIC codes for sector labels that have NO
existing code in the portfolio. Entities with an existing ENCORE unique code
or a plain ISIC code are enriched directly from the ENCORE data without
involving Claude.

The prompt therefore operates at sector-label level (one entry per unique
Industry/Sector Label that needs a code), not entity level. This keeps
interactions short and avoids repeating the same coding task for hundreds
of entities sharing the same label.
"""
from __future__ import annotations

# ── JSON response schema ──────────────────────────────────────────────────────
# Passed to claude_client.validate_response() to check Claude's JSON output.
# Keys are required field names; values are the expected Python types.

ISIC_MAPPING_SCHEMA: dict[str, type] = {
    "sector_label":       str,
    "suggested_isic_code": str,
    "suggested_isic_label": str,
    "confidence":         str,   # High | Medium | Low
    "reasoning":          str,
    "alternative_code":   str,
    "alternative_label":  str,
}

# ── Worked example (injected into the prompt) ──────────────────────────────────
# Illustrative only — values are invented. Shows all fields correctly populated.

ISIC_MAPPING_EXAMPLE = """\
[
  {
    "sector_label": "Palm Oil Cultivation",
    "suggested_isic_code": "0126",
    "suggested_isic_label": "Growing of oleaginous fruits",
    "confidence": "High",
    "reasoning": "The sector label and representative description clearly indicate palm oil cultivation. ISIC 0126 (Growing of oleaginous fruits) is the correct and most granular code for this activity in the ENCORE reference list.",
    "alternative_code": "",
    "alternative_label": ""
  },
  {
    "sector_label": "Commercial Development",
    "suggested_isic_code": "4100",
    "suggested_isic_label": "Construction of buildings",
    "confidence": "Medium",
    "reasoning": "The description mentions active construction of commercial buildings. ISIC 4100 is the best fit. Medium confidence because the label could also cover property holding or management activities (ISIC 6810), but the description emphasises construction.",
    "alternative_code": "6810",
    "alternative_label": "Real estate activities with own or leased property"
  },
  {
    "sector_label": "Logistics",
    "suggested_isic_code": "4923",
    "suggested_isic_label": "Freight transport by road",
    "confidence": "Low",
    "reasoning": "The description mentions road freight as the primary activity, but the label is broad and could encompass rail, warehousing, or freight forwarding. Low confidence — the analyst should confirm whether road freight is truly the dominant activity.",
    "alternative_code": "5210",
    "alternative_label": "Warehousing and storage"
  }
]"""

# ── Prompt template ───────────────────────────────────────────────────────────
# Placeholders (all required):
#   {batch_info}       — e.g. "BATCH 1 OF 2 — Labels 1–20 of 32. Process ONLY these 20."
#                        or   "Processing all 15 sector labels."
#   {isic_reference}   — pipe-delimited ENCORE ISIC list: "code|description|level" per line
#   {labels_json}      — JSON array of sector label objects from the portfolio
#   {example_response} — the ISIC_MAPPING_EXAMPLE string above

ISIC_MAPPING_PROMPT = """\
You are a nature risk assessment specialist. Your task is to map industry sector labels \
to ISIC Rev.4 codes for an ENCORE biodiversity risk screening.

The ISIC code is the sole lookup key for ENCORE ecosystem service dependency and \
pressure ratings across 38 dimensions. An incorrect code produces wrong nature-risk \
ratings for every entity in that sector throughout the entire assessment — accuracy is critical.

Each entry you will receive represents a unique industry sector label from a portfolio. \
Multiple individual assets or entities may share the same sector label, so your coding \
decision here applies to all of them.

{batch_info}

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
PART 1 — ENCORE ISIC REFERENCE LIST
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
These are ALL the ISIC codes covered by ENCORE. Your suggested_isic_code MUST
come from this list. Format: code|description|level (Class = most granular)

{isic_reference}

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
PART 2 — SECTOR LABELS TO CODE
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
{labels_json}

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
PART 3 — INSTRUCTIONS
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
For each sector label, produce one JSON object with these exact fields:

  sector_label          Copy the sector_label value exactly as given — used for matching.

  suggested_isic_code   Your recommended ISIC code. Must exist in the reference list above.
                        Always provide a code even if confidence is Low.

  suggested_isic_label  The description for that code from the reference list.

  confidence            Exactly one of: High | Medium | Low
                          High   — clear, unambiguous match
                          Medium — reasonable match but some uncertainty
                          Low    — best available match but significant uncertainty

  reasoning             2–3 sentences explaining your recommendation and any key
                        distinctions made (e.g. property management vs construction,
                        retail vs manufacturing). Reference the representative_description
                        where it informed your decision.

  alternative_code      Second-best ISIC code if genuinely close. Empty string if none.

  alternative_label     Description for the alternative. Empty string if none.

CODING RULES:
  • Property management / real estate (ISIC 68) vs construction (ISIC 41–43):
    "manages / leases / holds property" = 68; "builds / develops" = 41–43.
  • Retailers (ISIC 47) vs manufacturers (ISIC 10–33): "sells" ≠ "produces".
    Check whether the sector makes or sells.
  • Office / professional services are typically ISIC 69–74 depending on activity.
  • Residential property (letting/management) = ISIC 6820.
  • Gardens, parks, landscape maintenance = ISIC 8130.
  • Agriculture sub-sectors: use the most granular code available.
    Do not default to broad codes when a class-level code exists.
  • Always prefer the most specific (Class-level) ISIC code present in the reference list.
  • If the reference list does not contain a close match, pick the most relevant
    Group-level code and set confidence to Low.

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
PART 4 — REQUIRED OUTPUT FORMAT
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Return ONLY a JSON array — one object per sector label, in the same order as the input.
No markdown formatting. No explanation or commentary outside the JSON array.
Do not wrap the array in ```json``` code fences.

Illustrative example (do not copy these values — they are fictional):
{example_response}
"""
