---
name: docx-book-production
description: Build, edit, or verify a styled Reader DOCX edition using the project template and schema-safe WordprocessingML tools. Use for Word book production, contents pages, footnotes, ornaments, illustrations, or package repair.
---

# DOCX book production

Read `docs/agent-notes.md` and `rsarchive/README.md`. Use the Python 3.12 uv environment.

- Build with `uv run rsarchive docx` and `templates/print-template.docx`.
- Use `rsarchive.docxpackage` for every package write; do not merge ZIP packages or create WordprocessingML children with unordered generic insertion.
- Preserve a hand-reviewed export through a versioned edit chain rather than rebuilding it from raw sources.
- Never drive Microsoft Word through `active document`; use `rsarchive word-pdf`.

## Verification

1. Compare text coverage against the approved source word-for-word.
2. Run `uv run rsarchive docx-check FILE`.
3. Run the documented DOCX schema validation.
4. Render a copy with `uv run rsarchive word-pdf FILE`.
5. Inspect contents, page numbers, footnotes, images, styles, margins, and clipping.

Completion requires the candidate, verification evidence, and a note identifying its
source master and template revision.

