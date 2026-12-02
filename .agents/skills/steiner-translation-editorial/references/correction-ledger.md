# Correction ledger

Use one row per independently adjudicable correction.

| Field | Meaning |
| --- | --- |
| `correction_id` | Stable identifier |
| `ga` | GA designation |
| `lecture` | Date, sequence, or stable work identifier |
| `source_locus` | German page, paragraph, line, or anchor |
| `target_locus` | English paragraph, text anchor, or package location |
| `german` | Exact source reading |
| `current_english` | Exact current reading |
| `proposed_english` | Proposed replacement |
| `category` | Omission, mistranslation, terminology, transcription, punctuation, style |
| `rationale` | Evidence-based explanation |
| `dictionary_impact` | None, example, candidate sense, or proposed revision |
| `status` | Proposed, approved, rejected, withheld, unresolved, applied |
| `reviewer` | Person or review authority |
| `applied_version` | Master version containing the approved change |

Do not combine unrelated corrections in one row. A withheld or unresolved row remains in
the ledger and is never silently treated as approved.
