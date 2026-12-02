---
name: esoteric-source-intake
description: Acquire and normalize Rudolf Steiner web lectures, local documents, scanned books, OCR text, illustrations, and blackboard drawings. Use when beginning an edition from source material; do not use for translating or publishing an already normalized master.
---

# Esoteric source intake

Read `AGENTS.md`, `docs/agent-notes.md`, and the relevant package README before acting.

## Route the source

- RSArchive GA number or lecture URL: use `rsarchive` fetch, parse, and cycle commands.
- Archive.org or page-image book: use a named `ocrbook` profile.
- Existing DOCX or reviewed Markdown master: preserve it as finished editorial work and inspect it without regenerating from OCR.
- Illustrations and Tafeln: use `rsarchive images`; inline sketches and Tafeln have different publication rules.

Record the source identifier, location, edition or translation path, retrieval date,
checksum when local, language, and known rights restrictions. Cache material that will
be read repeatedly and fetch politely.

Never alter the source. Put normalized output and working data in an ignored work area.
Report source defects rather than silently repairing them.

Finish with a source inventory, normalized intermediate format, unresolved intake
problems, and the exact next pipeline stage.

