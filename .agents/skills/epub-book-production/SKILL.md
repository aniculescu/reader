---
name: epub-book-production
description: Build and validate a reflowable Kindle-friendly EPUB 3 from Reader lectures, a finished DOCX edition, or a reviewed Markdown master. Use for EPUB navigation, metadata, popup notes, images, covers, and Kindle reading-order QA.
---

# EPUB book production

Use `rsarchive.epub` for Lecture objects and `scripts/docx_epub.py` for a finished DOCX
edition. Do not fetch source text again when the DOCX is the approved master.

- Preserve headings, italics, verse, tables, images, footnotes, and return links.
- Use the styles in `templates/epub/style/`.
- Select only a Kindle cover for EPUB packaging; never substitute an A5 cover.
- Preserve metadata and chapter order from the approved edition.
- For a single GA volume, use `(GA-<number>) <English title>` as the filename stem, the embedded main title (dc:title), and the NCX book title when present. Use a lowercase leading “the” after the GA prefix, as in `(GA-104) the Apocalypse of St. John.epub`. Omit working-edition suffixes and verify the embedded main title matches the filename stem exactly.

Check ZIP structure and mimetype placement, XHTML/XML validity, EPUB navigation,
reading-order text against the master, note links and backlinks, image references,
cover media type, metadata, and EPUBCheck when available. Inspect the book in a Kindle
or equivalent renderer, including library-thumbnail readability of its cover.
