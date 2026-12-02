# Rudolf Steiner German-English Dictionary: Spreadsheet-First Plan

Status: adopted  
Validated: 2026-11-08  
Target project: this repository  
Editorial source: `.private/dictionary/Anthroposophy German Dictionary.xlsx`

## Decision

Use a structured spreadsheet as the human-edited source of truth for the dictionary.

The workbook separates meanings, examples, sources, and spelling forms into related sheets. JSON, SQLite, CSV, Markdown, TEI Lex-0, OmegaT glossaries, and TMX are generated outputs. They are not edited independently.

```text
Workbook → validated JSON release → dictionary.db and exports
```

## Why this approach

The primary work is editorial: comparing senses, recording context, reviewing translations, and adding evidence. A spreadsheet makes that work easier than editing SQLite directly while still providing enough structure for reliable validation and later database generation.

The workbook supports:

- one row per meaning in context
- short preferred, alternative, and rejected translations
- separate examples with GA and page metadata
- separate source records
- spelling and historical forms
- stable identifiers
- controlled review statuses
- agent-created candidates without automatic approval

## Current migration state

The active compatibility CSV resolves to the Reader project's private dictionary storage:

`.private/dictionary/Anthroposophy German Dictionary - Overview.csv`

`~/Downloads/Anthroposophy German Dictionary - Overview.csv` is a compatibility symlink to this private-overlay file.

The workbook migration contains:

- 1,054 source terms
- 1,055 initial sense rows
- 1,054 stable term IDs
- 4 candidate historical spelling relationships
- 3 initial source records

Most source rows are marked `imported`. Their complete English cells are preserved in both `Preferred` and `Legacy English` until editorial review separates meanings and alternatives.

`Empfindung` has been separated into a general provisional sense and a GA 115 provisional sense. `Sinneswahrnehmung` and `Seelenkenner` retain their GA 115 context.

## Workbook sheets

### `Senses`

The main editorial table. One row represents one meaning in a stated context.

Columns:

- `Term ID`
- `Sense ID`
- `German`
- `Part of speech`
- `Context type`
- `Context value`
- `Preferred`
- `Also`
- `Avoid`
- `Why`
- `Status`
- `Primary source ID`
- `Variants`
- `Related terms`
- `Found in`
- `Legacy English`
- `Last reviewed`
- `Reviewer`
- `Import row`

The `Legacy English` field preserves the imported cell exactly. It must remain available until a row has been reviewed and its meaning has been represented without semantic loss.

### `Examples`

One row per attested sentence or passage.

Columns:

- `Example ID`
- `Sense ID`
- `German example`
- `English example`
- `GA`
- `Catalog work ID`
- `Lecture date`
- `Place`
- `Printed page`
- `PDF page`
- `Source ID`
- `Status`
- `Note`

Do not store multiple examples in a `Senses` cell. Preserve the exact German and distinguish printed-page and PDF-page references.

### `Sources`

One row per dictionary, GA edition, translation, corpus, website, or other evidence source.

Columns:

- `Source ID`
- `Type`
- `Title`
- `Author/editor`
- `GA`
- `Edition/year`
- `Publisher`
- `URL or path` (legacy column name retained for compatibility)
- `SHA-256`
- `Rights status`
- `Citation`
- `Notes`

Use `Citation` for a compact source label, such as
`GA 90a — Selbsterkenntnis und Gotteserkenntnis I` or
`Anthroposophy_German_Dictionary_GA90a_v27.csv`.
Use the GA identifier, including any letter suffix, and the title for a GA
work. Use the bare filename with its extension for a file-based source
without a sufficient bibliographic identifier. Keep the existing `URL or path`
column empty for GA citations unless the source file's name helps identify or
distinguish that copy. Use only the bare filename for a local file in that
column.

Use the existing edition, language (where needed in the citation or notes),
and checksum fields to distinguish different witnesses when a GA number,
title, or filename is shared. Record lecture, paragraph, or page in
`Examples`. Use `Source ID` for linking, regardless of how the source is
stored on disk. Keep local paths, whether absolute or relative, and local
file links out of source fields, notes, and generated releases.

### `Forms`

Spelling, historical, orthographic, and inflected forms linked to a stable term.

Columns:

- `Form ID`
- `Term ID`
- `Lemma`
- `Form`
- `Form type`
- `Notes`
- `Source ID`
- `Status`

### `Lists`

Controlled values used by spreadsheet validation, including statuses, context types, parts of speech, form types, rights statuses, and source types.

### `Read Me`

Explains the editorial rules, release flow, and agent permissions.

## Review statuses

- `imported`: preserved from the legacy dictionary but not yet sense-normalized
- `candidate`: proposed by an agent, import, or reviewer and awaiting evidence
- `provisional`: supported but still context-dependent or awaiting final review
- `approved`: reviewed and accepted for a stated sense and context
- `disputed`: credible evidence supports more than one interpretation
- `deprecated`: retained for history but no longer recommended

Agents may add `imported`, `candidate`, and `provisional` records. They must not create or change a record to `approved` without explicit review.

## Editing rules

1. Preserve stable IDs.
2. Add a new `Senses` row when the meaning or contextual translation differs materially.
3. Do not overwrite a general sense with a volume-specific interpretation.
4. Keep `Preferred` concise.
5. Put usable alternatives in `Also`.
6. Put misleading or rejected renderings in `Avoid`.
7. Explain the distinction briefly in `Why`.
8. Store every example in `Examples`.
9. Link reviewed decisions to a `Sources` record.
10. Deprecate rather than delete reviewed historical decisions.

## Evidence hierarchy

Use this order for difficult terminology:

1. The same expression elsewhere in the same lecture or text
2. Related lectures from the same period or cycle
3. Books written and reviewed directly by Steiner
4. Steiner's explicit definitions
5. Local German GA editions and their editorial apparatus
6. Period philosophical dictionaries
7. DTA, DWDS, DWB, and contemporary literature
8. Authors Steiner discusses
9. Period Theosophical, mystical, and esoteric sources
10. Established anthroposophical English usage
11. General bilingual dictionaries
12. Machine-generated suggestions

Machine-generated suggestions may create candidates but may not directly create approved senses.

## Catalog integration

The dictionary workbook remains independent from `catalog.db`, but examples may carry:

- GA identifier
- catalog work ID
- lecture date
- place
- printed page
- PDF page

The release validator should confirm catalog IDs and report missing or ambiguous links. GA and bibliographic fields remain as durable fallbacks if an internal catalog ID changes.

## Release workflow

### 1. Editorial changes

Reviewers and agents edit the workbook. New rows begin as `candidate`, `provisional`, or `imported`.

### 2. Validation

Before release, check:

- stable IDs are unique
- required fields are present
- statuses use controlled values
- every example resolves to a sense
- every source reference resolves
- new or revised source references and notes contain no local file paths
- approved senses have evidence or documented justification
- catalog links resolve or are explicitly unresolved
- duplicate normalized terms and contexts are reviewed
- the legacy import is fully accounted for

### 3. JSON release

Generate deterministic JSON with a formal JSON Schema. The JSON is the versioned machine-readable release artifact and should be committed for meaningful Git diffs.

### 4. Reader index

Generate `dictionary.db` from the validated JSON. SQLite provides Reader lookup, joins, and FTS5 search but is not edited directly.

### 5. Compatibility exports

Generate:

- two-column CSV
- structured editorial CSV
- Markdown glossary
- TEI Lex-0
- OmegaT glossary
- TMX from approved aligned examples

Do not edit generated outputs independently.

## Local-first enrichment

Add evidence from local material before consulting online sources:

1. Completed translations in the Reader project
2. Local German GA PDFs
3. German text extracted during catalog work
4. Existing translation notes
5. Local blackboard transcriptions

Only use online resources for missing or conflicting evidence.

## GA 25 and blackboard review

GA 25 terminology should be extracted from the local German edition and added as candidates with examples and source records.

The blackboard words `gehen` and `laufen` should be added only if their contrast or contextual use matters to translation. Ordinary vocabulary need not become specialist headwords merely because it appears on a blackboard.

## Versioning and backups

For every release:

1. save a timestamped workbook backup
2. validate workbook references and controlled values
3. generate deterministic JSON
4. generate `dictionary.db`
5. generate compatibility exports
6. record a changelog
7. retain the previous release for recovery

Suggested release names:

- `initial-spreadsheet-import`
- `v1-normalized`
- `ga115-psychosophy-review`
- `ga25-review`
- `translation-update-2027-01`

## First milestone

1. Adopt the workbook as the editorial source.
2. Preserve and review all imported rows.
3. Review duplicate and historical spelling candidates.
4. Add stable example and source identifiers.
5. Implement workbook validation.
6. Generate deterministic JSON.
7. Generate the first Reader SQLite index.
8. Update project scripts and instructions to stop treating the two-column CSV as canonical.

## Acceptance criteria

The first usable release is complete when:

- all current source rows remain accounted for
- every term and sense has a stable ID
- distinct contextual meanings can be stored separately
- examples and sources are related through stable IDs
- agents cannot silently create approved terminology
- GA 115 distinctions remain preserved
- the workbook validates without broken references
- a deterministic JSON release is generated
- Reader can build and query `dictionary.db`
- compatibility CSV can be reproduced from the workbook
- project documentation identifies the workbook as the editorial source

