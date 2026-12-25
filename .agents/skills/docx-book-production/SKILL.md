---
name: docx-book-production
description: Build, edit, or verify a styled Reader DOCX edition using the project template and schema-safe WordprocessingML tools. Use for Word book production, contents pages, footnotes, ornaments, illustrations, or package repair.
---

# DOCX book production

Read `docs/agent-notes.md` and `rsarchive/README.md`. Use the Python 3.12 uv environment.

- Build with `uv run rsarchive docx` and `templates/print-template.docx`.
- Use `rsarchive.docxpackage` for every package write; do not merge ZIP packages or create WordprocessingML children with unordered generic insertion.
- Preserve a hand-reviewed export through a versioned edit chain rather than rebuilding it from raw sources.
- Apply detailed contents and native footnotes to an approved existing export with `uv run --extra edition rsarchive apparatus-docx`; write a separate output and retain its JSON placement report. Use exact `--replace` only for a correction already supported by the evidence hierarchy and recorded in the private ledger.
- Never drive Microsoft Word through `active document`; use `rsarchive word-pdf`.
- Register every new GA volume in the catalog: build with `docx --ga N … --catalog`, link the final export with `volume_index.attach_document` (library `exports`), then regenerate `dump.sql`. See "Registering a volume in the catalog" in `docs/agent-notes.md`. The catalog never stores lecture text.
- Caption every sketch that carries German text with an English caption directly beneath it.

## Verification

1. Compare text coverage against the approved source word-for-word.
2. Run `uv run rsarchive docx-check FILE`.
3. Run the documented DOCX schema validation.
4. Render a copy with `uv run rsarchive word-pdf FILE`.
5. Inspect contents, page numbers, footnotes, images, styles, margins, and clipping.
6. For a linked static contents page, run `contents-pages --linked` from the first Word proof, render again, and run `contents-pages --check --linked` against the final proof.

Completion requires the candidate, verification evidence, and a note identifying its
source master and template revision.

