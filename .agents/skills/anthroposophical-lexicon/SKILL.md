---
name: anthroposophical-lexicon
description: Consult, extend, validate, and release the project's provenance-aware German-English anthroposophical dictionary. Use when translation work creates terminology questions, candidate senses, examples, forms, or dictionary corrections.
---

# Anthroposophical lexicon

The editorial master is `.private/dictionary/Anthroposophy German Dictionary.xlsx`.
The compatibility CSV is generated and is not authoritative. Read `AGENTS.md` and
`plans/steiner_dictionary_spreadsheet_plan.md` before editing.

## Editorial rules

- Search lexemes, forms, senses, examples, and sources before adding anything.
- Represent a materially different contextual meaning as a separate sense.
- Preserve established valid meanings; do not generalize from one passage.
- Put every attested passage in `Examples` and connect it to a source record.
- Cite Steiner works by GA identifier and title, keeping suffixes such as `90a`.
  Add edition details when needed to identify the text. For a source best
  identified as a file, use its filename including its extension.
- Keep absolute and relative filesystem paths out of dictionary citations,
  source records, notes, and exports. Store passage locators in `Examples`
  and use `Source ID` to connect the records.
- New or imported records remain candidate, provisional, or imported until reviewed.
- Ask rather than guess when a preferred translation or sense boundary is uncertain.

Validate the workbook, generate deterministic JSON, build the Reader SQLite index, and
then generate compatibility exports. Never edit generated JSON, SQLite, CSV, Markdown,
TEI, OmegaT, or TMX outputs independently.

At handoff, state whether the workbook was actually saved and verified, which rows
changed, and which questions remain pending.

