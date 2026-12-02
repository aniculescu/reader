---
name: publication-release-audit
description: Audit a Reader publication release across source completeness, DOCX, EPUB, PDF, cover, metadata, images, notes, dictionary provenance, and recoverability. Use before declaring an edition final or distributing it.
---

# Publication release audit

Read `references/release-manifest.md`. Audit the supplied artifacts without rebuilding
them unless repair is explicitly requested.

## Required checks

- Identify the approved source master, edition scripts, template revision, dictionary release, and cover manifest.
- Compare reading-order text against the approved source, not just counts.
- Run the project test and lint checks relevant to changed reusable code.
- DOCX: package check, schema validation, Word render, contents, notes and images.
- EPUB: structure, navigation, reading order, links, images, cover and EPUBCheck.
- PDF: trim, margins, fonts, clipping, pagination and requested print profile.
- Cover: exact metadata, dimensions, safe area, thumbnail and grayscale tests.
- Confirm every output can be reproduced or restored and record hashes.

Return pass, warning, and failure findings. A failure prevents a final-ready claim;
warnings must be acknowledged or resolved. Do not modify release artifacts during an
audit-only request.

