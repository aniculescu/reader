# Superseded: SQLite-First Dictionary Plan

This proposal was superseded on 2026-11-08 by `steiner_dictionary_spreadsheet_plan.md`.
The structured workbook is now the editorial source of truth. JSON and SQLite are generated release and Reader-index formats.

# Rudolf Steiner German-English Dictionary: SQLite Migration and Enrichment Plan

Status: proposed  
Validated: 2026-11-01  
Target project: this repository  
Recommended canonical database: `dictionary.db` (SQLite)

## Outcome

Move the Anthroposophy German Dictionary into the Reader project and replace the two-column CSV as the canonical store with a provenance-aware SQLite dictionary.

The dictionary will represent distinct senses, translations, variants, examples, attestations, and review decisions. It will link usage examples to the catalog's works and volumes while remaining independently versioned because terminology will change more frequently than the Rudolf Steiner catalog.

CSV will remain available as a generated editing and interchange format. TEI Lex-0 will be the archival export, and TMX will be used for sentence and paragraph translation memory.

## Decisions

1. Use SQLite rather than PostgreSQL. The dictionary is small, local, offline, and primarily single-user.
2. Use a separate `dictionary.db` rather than storing the lexicon directly in `catalog.db`.
3. Keep `catalog.db` as the authority for works, volumes, dates, and manifestations.
4. Link dictionary attestations to catalog records using stable references plus durable bibliographic fallbacks such as GA identifier, lecture date, and page.
5. Treat a sense, not a spelling, as the unit of translation approval.
6. Preserve existing translations and qualifications during migration. Do not flatten several meanings into one preferred English word.
7. Require source evidence for approved terminology.
8. Keep uncertainty and disagreement visible through controlled review statuses.
9. Store examples as first-class records, not as prose appended to a translation cell.
10. Export CSV, Markdown, TEI Lex-0, and OmegaT glossaries from SQLite. Do not edit multiple competing master copies.

## Why a separate SQLite database

The catalog and dictionary have different update rhythms:

- The catalog receives a one-time baseline seed and occasional editorial or translation updates.
- The dictionary grows continuously as translations are reviewed.
- A dictionary change should not require rebuilding or redistributing the catalog seed.
- A catalog rebuild should not risk overwriting lexicographic decisions.

Reader can attach both databases in one SQLite connection when a query needs catalog context:

```sql
ATTACH DATABASE 'catalog.db' AS catalog;
ATTACH DATABASE 'dictionary.db' AS dictionary;
```

Cross-database foreign keys are not available in SQLite, so dictionary records will retain both a catalog reference and a bibliographic fallback. A validation command will report broken or ambiguous catalog links.

Advantages:

- independent backup and release history
- safer catalog reseeding
- smaller, purpose-specific migrations
- dictionary releases can be shared without the entire catalog
- Reader can still query both databases together

Tradeoff:

- relationships to `catalog.db` must be validated by application code rather than enforced by a cross-database foreign key

If the Reader later requires strict cross-table foreign keys more than independent lifecycle management, the lexicon tables can be migrated into `catalog.db` without changing their logical model.

## Validated current state

### Active dictionary

The active dictionary is currently outside the Reader project at:

`~/Downloads/Anthroposophy German Dictionary - Overview.csv`

Validated characteristics:

- 1,019 records
- 2 columns: `German` and `English`
- no blank German or English cells
- 5 normalized duplicate headword groups, covering 10 rows
- multiline cells are present
- terms, alternative translations, domain qualifications, examples, and editorial explanations are combined in the same English field
- no stable entry or sense identifiers
- no structured source citations, review status, or change history

The normalized duplicate groups found during validation include:

- `Bewusstseinsseele` / `Bewußtseinsseele`
- `Gegenstandsbewusstsein` / `Gegenstandsbewußtsein`
- `Oberbewusstsein` / `Oberbewußtsein`
- `Unterbewusstsein` / `Unterbewußtsein`
- `vorstellen` / `Vorstellen`

These are not necessarily erroneous duplicates. Some are spelling variants, while `vorstellen` and `Vorstellen` may differ by grammatical use. Migration must classify them rather than deleting one row.

The CSV includes legitimate multiline entries such as lists of evolutionary spheres and regions of Spirit-land. Different CSV parsers do not handle the file consistently, which reinforces the need for a structured canonical store and a tested export process.

### Existing protected copy

A prior copy exists at:

`exports/backups/psychosophy-before-2026-10-09/Anthroposophy German Dictionary - Overview.csv`

The current active file differs from that copy by:

- two added entries: `Seelenkenner` and `Sinneswahrnehmung`
- one revised entry: `Empfindung`

Those changes contain GA 115 Psychosophy-specific qualifications. They must be preserved as sourced senses or usage notes during migration rather than collapsed back into general translations.

### GA 25 and blackboard terms

The present two-column file contains no explicit GA 25 citation structure. Text searches cannot reliably prove whether a term came from GA 25 because source provenance is not recorded.

The blackboard words `gehen` and `laufen` are not present as headwords in the current dictionary.

They should not be added merely because they occur on a blackboard. The migration should create candidate entries only when one of these conditions applies:

- Steiner uses the word in a distinctive technical or pedagogical sense.
- A translation decision needs an explicit contrast between the terms.
- The blackboard sentence is useful as a reviewed contextual example.

If their meanings are ordinary, the better treatment may be to store the sentence as an example attached to a broader translation decision rather than expanding the specialist glossary with common vocabulary.

## Project layout

Recommended structure:

```text
reader/
  dictionary.db                 generated local database
  dictionary/
    README.md
    schema.sql
    dump.sql                    deterministic committed snapshot
    migrations/
    scripts/
    sources/
      manifests/
    exports/
      csv/
      markdown/
      tei/
      omegat/
      tmx/
    tests/
  plans/
    steiner_dictionary_sqlite_plan.md
```

The original imported CSV should be stored as a protected, checksum-recorded source snapshot. The application should never write back to the original source file.

Because the repository currently ignores `*.csv` and `exports/`, explicit `.gitignore` exceptions will be needed for any small, intentionally versioned dictionary exports. `dictionary.db` should be ignored as a generated local artifact, while `schema.sql`, migrations, tests, and the deterministic `dump.sql` should be committed.

## Evidence hierarchy

Use this order when reviewing a difficult translation:

1. The same expression elsewhere in the same lecture or text
2. Related lectures from the same period or cycle
3. Books written and reviewed directly by Steiner
4. Steiner's explicit definitions or explanations
5. Local German GA editions and their editorial apparatus
6. Period philosophical dictionaries such as Eisler, Kirchner, and Mauthner
7. Dated evidence in DTA, DWDS, DWB, and contemporary literature
8. Authors Steiner discusses, such as Goethe, Kant, Fichte, Schelling, Hegel, and Böhme
9. Period Theosophical, mystical, occult, and Christian-esoteric sources
10. Established anthroposophical English usage
11. General bilingual dictionaries
12. Machine translation or language-model suggestions

Machine-generated suggestions may create candidates but may not directly create approved senses.

## Target data model

### `dictionary_releases`

Records named dictionary releases and manual update batches.

Suggested fields:

- `release_id`
- `name`
- `release_type` (`initial_import`, `translation_update`, `correction`, `source_enrichment`)
- `effective_date`
- `created_at`
- `created_by`
- `notes`

### `import_runs`

Records reproducible imports.

Suggested fields:

- `import_id`
- `release_id`
- `source_id`
- `started_at`
- `completed_at`
- `source_sha256`
- `parser_version`
- `rows_seen`
- `rows_imported`
- `warnings`
- `status`

### `sources`

Describes each dictionary, GA volume, corpus, translation, website, or other source.

Suggested fields:

- `source_id`
- `source_type`
- `title`
- `author_or_editor`
- `publisher`
- `publication_year`
- `edition_statement`
- `url`
- `local_path`
- `sha256`
- `license_status`
- `citation_text`
- `notes`

### `lexemes`

Represents the headword independent of individual meanings.

Suggested fields:

- `lexeme_id`
- `lemma_de`
- `normalized_lemma_de`
- `part_of_speech`
- `separable_prefix`
- `gender`
- `created_at`
- `updated_at`

Uniqueness should not be imposed on spelling alone because capitalization and grammatical category can distinguish valid lexemes.

### `forms`

Stores spelling, historical, inflected, and orthographic variants.

Suggested fields:

- `form_id`
- `lexeme_id`
- `form_de`
- `normalized_form_de`
- `form_type` (`preferred`, `historical`, `orthographic`, `inflected`, `compound_variant`)
- `period_start`
- `period_end`
- `notes`

This table handles `Bewusstsein` and `Bewußtsein` without creating unrelated duplicate entries.

### `senses`

Represents one meaning in a stated context.

Suggested fields:

- `sense_id`
- `lexeme_id`
- `definition_de`
- `definition_en`
- `steiner_usage_note`
- `historical_period`
- `scope_note`
- `review_status`
- `confidence`
- `created_at`
- `last_reviewed_at`
- `superseded_by_sense_id`

Controlled review statuses:

- `candidate`
- `provisional`
- `approved`
- `disputed`
- `deprecated`

Approval applies to a sense and context, not automatically to every occurrence of the spelling.

### `domains`

Controlled subject vocabulary such as:

- anthroposophy
- philosophy
- epistemology
- psychology
- education
- medicine
- theology
- Christology
- occultism
- social thought
- natural science
- eurythmy

### `sense_domains`

Many-to-many assignment of senses to domains.

Suggested fields:

- `sense_id`
- `domain_id`
- `is_primary`

### `translations`

Stores individual English renderings and their status.

Suggested fields:

- `translation_id`
- `sense_id`
- `text_en`
- `translation_role` (`preferred`, `alternative`, `literal`, `traditional`, `avoid`, `deprecated`)
- `locale`
- `register`
- `context_note`
- `rationale`
- `review_status`
- `source_id`
- `created_at`
- `last_reviewed_at`

A comma-separated English cell must be split only after review. A list may represent synonyms, context-specific alternatives, or genuinely distinct senses.

### `examples`

Stores contextual use as first-class evidence.

Suggested fields:

- `example_id`
- `sense_id`
- `source_id`
- `text_de`
- `text_en`
- `translation_status`
- `context_before`
- `context_after`
- `page_printed`
- `page_pdf`
- `paragraph_locator`
- `lecture_date`
- `location`
- `notes`

Examples must preserve the exact source German. A normalized search form may be stored separately but must never replace the quotation.

### `catalog_links`

Links a source or example to the Reader catalog.

Suggested fields:

- `catalog_link_id`
- `example_id` or `source_id`
- `catalog_entity_type` (`work`, `volume`, `manifestation`)
- `catalog_entity_id`
- `identifier_scheme`
- `identifier_value`
- `ga_identifier`
- `lecture_date`
- `link_status` (`resolved`, `ambiguous`, `missing`, `stale`)
- `last_validated_at`

The GA identifier, date, page, and source title remain as durable fallback evidence if an internal catalog ID changes.

### `attestations`

Records evidence supporting or challenging a sense or translation.

Suggested fields:

- `attestation_id`
- `sense_id`
- `translation_id`
- `source_id`
- `attestation_type` (`Steiner_usage`, `definition`, `historical_usage`, `published_translation`, `external_dictionary`, `editorial_inference`)
- `quotation`
- `locator`
- `interpretation`
- `supports`
- `confidence`
- `created_at`

Separate the source quotation from the editor's interpretation.

### `compounds`

Stores German compound analyses without treating morphology as final semantics.

Suggested fields:

- `compound_id`
- `lexeme_id`
- `analysis_de`
- `component_json`
- `relationship_note`
- `literal_candidate_en`
- `review_status`
- `source_id`

Preserve the unsplit form and allow more than one proposed analysis.

### `relations`

Connects lexemes, senses, or concepts.

Suggested relations include:

- synonym
- near-synonym
- antonym
- broader
- narrower
- related
- compound-of
- contrasted-with
- historical-form-of

### `review_events`

Provides an append-only editorial history.

Suggested fields:

- `review_event_id`
- `entity_type`
- `entity_id`
- `action`
- `old_value_json`
- `new_value_json`
- `reason`
- `source_id`
- `reviewer`
- `created_at`

Do not erase deprecated translations or earlier decisions. Mark their status and retain the reason for the change.

## Migration workflow

### Phase 1: protect and inventory

1. Create a new immutable snapshot of the active Downloads CSV.
2. Record file size, checksum, modified time, row count, and parser warnings.
3. Preserve the existing Reader backup and document its relationship to the active file.
4. Inventory scripts and prompts that currently reference the Downloads path.
5. Create a source and licensing register.
6. Add automated tests for reading multiline CSV records.

Deliverable: protected source snapshots and an inventory report.

### Phase 2: create the SQLite foundation

1. Add `dictionary/schema.sql` and numbered migrations.
2. Create `dictionary.db` from the schema.
3. Add foreign keys within the dictionary and enable them on every connection.
4. Add uniqueness rules for stable IDs and normalized lookup keys without collapsing valid variants.
5. Add FTS5 indexes for German forms, definitions, translations, notes, and examples.
6. Add deterministic dump and restore commands.
7. Add integrity, foreign-key, and round-trip tests.

Deliverable: an empty, tested dictionary database.

### Phase 3: import the current CSV without semantic loss

The first import must be conservative:

1. Create one lexeme per source headword unless a normalized variant match is certain.
2. Preserve every original German and English cell verbatim in an import staging table.
3. Assign stable IDs.
4. Create provisional senses rather than asserting that every comma-separated translation is a synonym.
5. Identify possible spelling variants and duplicates for review.
6. Preserve GA 115 qualifications as explicit notes and evidence.
7. Mark entries without reconstructed sources as `provisional`, not `approved`.
8. Produce a reconciliation report showing every source row and its imported records.

No source row may disappear silently.

Deliverable: a lossless initial SQLite import with a review queue.

### Phase 4: normalize lexemes and senses

1. Review normalized duplicate groups.
2. Split orthographic variants into `forms` where appropriate.
3. Keep noun/verb or other grammatical distinctions separate where necessary.
4. Split multi-sense rows only when context or evidence supports the distinction.
5. Classify English renderings as preferred, alternative, literal, traditional, avoid, or deprecated.
6. Add parts of speech and domains.
7. Record a review event for every semantic change from the source CSV.

Deliverable: dictionary release `v1-normalized`.

### Phase 5: add examples from local Steiner sources

Use local sources before online resources:

1. Completed German-English translations in the Reader project
2. The external local German GA PDF collection
3. German text already extracted during catalog seeding
4. Existing translation notes and editorial decisions
5. Local blackboard-drawing transcriptions

For each example:

1. Preserve the exact German sentence or passage.
2. Store an approved English translation where available.
3. Record GA identifier, work, date, place, printed page, PDF page, and paragraph locator.
4. Link the example to the correct sense.
5. Distinguish Steiner's own written text from stenographic transcription and later editorial material.

Deliverable: a searchable contextual example layer.

### Phase 6: review GA 25 and blackboard candidates

1. Extract candidate terminology from the local German GA 25 edition.
2. Match candidates against existing lexemes and senses.
3. Add GA 25 examples and provenance before proposing new translations.
4. Review `gehen` and `laufen` in the blackboard context.
5. Add them only if their contrast or contextual use matters to translation.
6. If they remain ordinary vocabulary, retain the sentence as evidence without promoting both words into the specialist glossary.

Deliverable: a reviewed GA 25 and blackboard terminology batch, not an automatic word dump.

### Phase 7: enrich from external lexical sources

Only after local evidence has been exhausted, consult:

1. DWDS, DWB, DTA, and Wörterbuchnetz
2. Eisler, Kirchner, and Mauthner
3. German Wiktionary or other reusable lexical datasets
4. FreeDict and DBnary for candidate translations
5. Period philosophical, Theosophical, mystical, and occult sources
6. Established published anthroposophical translations

Imported data remains distinct from reviewed Steiner terminology. Record source version, license, quotation, and locator.

Deliverable: an evidence layer with clear reuse rights.

### Phase 8: Reader integration

1. Update project configuration so the Reader discovers `dictionary.db` inside the project rather than `~/Downloads`.
2. Replace hard-coded Downloads paths in scripts with one configurable dictionary location.
3. Provide a lookup API supporting exact, normalized, variant, compound-component, domain, GA, date, and full-text searches.
4. Allow Reader to attach `catalog.db` and `dictionary.db` together.
5. Display preferred translation, alternatives, warnings, examples, and evidence separately.
6. Make candidate and disputed entries visually distinct from approved senses.
7. Add commands for creating candidates during translation without approving them automatically.
8. Update `AGENTS.md` only after the canonical database and update command are operational.

Deliverable: Reader uses the project-local dictionary as its source of truth.

### Phase 9: exports and translation memory

Generate:

- a simple two-column CSV for compatibility
- a reviewed, multi-column CSV for editorial work
- a human-readable Markdown glossary
- an OmegaT glossary
- TEI Lex-0 for archival interchange
- TMX for approved aligned sentence and paragraph translations

Every export must include a release identifier and be reproducible from `dictionary.db`.

Restricted private-reference material must be omitted from public exports.

Deliverable: versioned dictionary and translation-reference packages.

## Search design

Use normalized lookup alongside exact source preservation.

Search should support:

- exact German form
- case-insensitive lookup
- `ß` and `ss` variants
- historical orthography
- inflected forms
- compound components
- German and English definitions
- preferred and alternative translations
- rejected translations
- domains
- GA identifiers
- lecture dates and locations
- source titles
- review status

FTS5 tables are derived indexes and can be rebuilt. They are not canonical storage.

## Translation workflow

For each new translation:

1. Resolve terms against approved senses.
2. Show examples from the same GA volume or period first.
3. Show contextual alternatives rather than a flat list of synonyms.
4. Flag candidates, provisional senses, and disputed translations.
5. Record new decisions with their source passage.
6. Require review before changing an approved preferred translation.
7. Add the final aligned sentence or paragraph to TMX.
8. Add new terminology as a candidate first, then approve it separately.

This follows the project rule that uncertain interpretations must not be recorded as settled terminology.

## Validation

### Import validation

- all 1,019 source rows are accounted for
- original German and English cell text is preserved
- multiline records round-trip correctly
- no blank lexemes or senses are introduced
- normalized duplicates are reviewed, not automatically deleted
- the GA 115 additions and revision remain present

### Relational validation

- foreign keys inside `dictionary.db` pass
- every translation belongs to a sense
- every sense belongs to a lexeme
- every example identifies a source
- every approved translation has evidence or a documented contextual justification
- catalog links resolve or carry an explicit unresolved status
- deprecated records retain their replacement and review history

### Search validation

- exact and normalized spelling searches agree where appropriate
- `Bewusstsein` finds `Bewußtsein` variants without erasing their spelling history
- compound lookup works by full form and component
- GA, date, domain, and source filters return the correct examples
- rejected translations can be found but are not presented as preferred

### Export validation

- SQLite-to-CSV-to-staging round trip preserves intended content
- TEI Lex-0 validates against its schema
- TMX opens in OmegaT
- restricted evidence is absent from distributable exports
- every output identifies the dictionary release

## Release and backup policy

Use named releases such as:

- `initial-csv-import`
- `v1-normalized`
- `ga115-psychosophy-review`
- `ga25-review`
- `translation-update-2027-01`

Before every release:

1. run integrity and foreign-key checks
2. validate catalog links
3. run import/export round-trip tests
4. create a timestamped backup
5. create a deterministic SQL dump
6. generate changelog entries
7. generate approved exports

Backups should be recoverable, not merely additional untracked copies.

## Licensing controls

Each source receives one status:

- `open_redistributable`
- `public_domain_text`
- `reference_only`
- `private_research`
- `unknown`

For GA material, distinguish:

- Steiner's underlying spoken or written content
- stenographer or listener transcription
- later editorial reconstruction
- notes and scholarly apparatus
- typography and scan of a particular edition
- existing English translation

These layers can have different rights. A source may guide a private translation decision without being eligible for public export.

## SQLite versus PostgreSQL

SQLite is sufficient because:

- 1,019 current rows and future contextual records are small
- the Reader is local and single-user
- the dictionary must work offline
- backup and distribution should remain simple
- FTS5 provides adequate full-text search
- updates are curated rather than high-concurrency transactions

Reconsider PostgreSQL only if the dictionary becomes a hosted collaborative editing service with concurrent reviewers, accounts, permissions, and server-side workflows.

Keep migrations and SQL portable so a future move remains possible.

## Risks and tradeoffs

### Separate `dictionary.db`

Pros:

- isolates frequent dictionary edits from catalog reseeding
- independent releases and backups
- easy to distribute the dictionary separately
- reduces risk of losing curated decisions

Cons:

- cross-database relationships cannot use foreign-key enforcement
- Reader must attach two databases for combined queries
- catalog links need explicit validation

### SQLite canonical store

Pros:

- supports multiple senses, examples, and evidence cleanly
- transactional updates
- strong local search
- portable and offline
- deterministic exports

Cons:

- less convenient than a spreadsheet for casual bulk review
- requires forms or commands for safe editing
- schema migrations must be maintained

### CSV as a generated export

Pros:

- easy to inspect and share
- compatible with existing scripts
- useful for batch review

Cons:

- cannot safely represent relational provenance and multiple examples
- multiline fields and embedded punctuation remain fragile
- simultaneous edits cannot be reconciled reliably

### Rich contextual examples

Pros:

- makes sense selection evidence-based
- preserves GA, date, page, and domain context
- improves translation consistency

Cons:

- requires careful citation and rights handling
- examples need human review
- full-text storage may increase the private/public export distinction

## Acceptance criteria for the first usable release

The dictionary migration is complete when:

- the active Downloads CSV has a protected, checksummed source snapshot
- all 1,019 records are represented without semantic loss
- every lexeme and sense has a stable identifier
- spelling variants are modeled explicitly
- distinct senses can carry separate preferred translations
- every active record has a review status
- examples can store German, English, GA, work, date, place, and page
- GA 115 changes are preserved with provenance
- GA 25 candidates and the `gehen`/`laufen` blackboard context have been reviewed
- Reader scripts no longer depend on the hard-coded Downloads path
- dictionary and catalog links can be validated
- FTS5 searches work for German, English, variants, domains, and identifiers
- CSV, Markdown, TEI Lex-0, OmegaT glossary, and TMX exports are reproducible
- backups and deterministic restore have been tested
- project documentation and `AGENTS.md` identify the new canonical database

## Recommended first milestone

Limit the first implementation milestone to:

1. Protected source snapshot
2. `dictionary.db` schema and migrations
3. Lossless import of all current CSV rows
4. Stable lexeme and provisional sense identifiers
5. Normalized variant and duplicate review report
6. GA 115 provenance preservation
7. Basic FTS5 lookup
8. Compatibility CSV export
9. Reader configuration pointing to the project-local dictionary

Do not begin large external dictionary or corpus imports until this migration round-trips cleanly and the editorial workflow is usable.

