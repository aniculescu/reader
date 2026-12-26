# Portable capabilities

The Reader repository is the portable implementation of the esoteric publishing workflow.
Its Python packages perform deterministic work; repository skills select and coordinate
those tools without duplicating them.

## Capability map

| Capability | Use it for | Existing implementation |
| --- | --- | --- |
| `esoteric-source-intake` | RSArchive pages, local documents, scans, OCR and figures | `rsarchive.fetch`, `rsarchive.parse`, `rsarchive.images`, `ocrbook` |
| `steiner-research-concordance` | Catalog research, related lectures, editions, translators and cross-references | `rsarchive.catalog`, `catalog.db`, `lectures.json` |
| `steiner-topic-compilation` | Topic reading sequences, reviewable source selection, related authors and annotated DOCX compilation | `rsarchive.catalog`, `rsarchive.compilation`, DOCX production skills |
| `steiner-translation-editorial` | Translation, source alignment, correction adjudication and completeness audits | Project guidance, private volume audits, dictionary |
| `anthroposophical-lexicon` | Dictionary lookup, candidate terms, examples, review and releases | `.private/dictionary/`, dictionary plans |
| `scholarly-edition-builder` | Annotated editions, apparatus, source-critical notes and compilations, including finished-DOCX enrichment | `rsarchive.apparatus`, `rsarchive.docxapparatus`, `rsarchive.compilation`, edition scripts |
| `docx-book-production` | Styled Word editions, finished-DOCX apparatus application, and structural verification | `rsarchive docx`, `rsarchive apparatus-docx`, `ocrbook build --format docx`, `docx-check`, `word-pdf`, templates |
| `epub-book-production` | Kindle-friendly EPUB 3 editions | `rsarchive.epub`, `scripts/docx_epub.py`, EPUB templates |
| `print-publication-preflight` | Print PDF rendering and publication-readiness checks | `word-pdf`, `contents-pages`, `pdf-link-check`, print template |
| `esoteric-cover-production` | A5, KDP and Scribe cover variants | [Manifest-driven cover template](cover-production.md), `temp_covers/GA-NNN/`, EPUB cover discovery |
| `steiner-visual-assets` | Sketches, Tafeln, board PDFs (print and Paper Pro, from a GA or supplied images plus context), restored diagrams, localized labels and animations | `rsarchive images`, `tafel-pdf --layout print/paperpro --context`, OCR figures, private scripts |
| `publication-release-audit` | Cross-format completion and release evidence | Tests, DOCX checks, Word rendering and release manifest reference |

## Design rules

1. Skills provide judgment, routing and completion criteria.
2. Python and JavaScript tools perform reproducible transformations.
3. Templates and fonts remain assets rather than instructions.
4. The dictionary and catalog remain durable data stores.
5. Volume-specific evidence and copyrighted text remain private.
6. A release is complete only when its format-specific checks and source-completeness checks pass.

## Adding a capability

Add a new skill only when the workflow is repeated and requires non-obvious judgment.
Extend `rsarchive` or `ocrbook` when the missing behavior is deterministic and reusable.
Put one-book corrections in the private overlay, not in a public skill or package.
