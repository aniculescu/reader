---
name: esoteric-cover-production
description: Research, design, compose, and validate reproducible book covers for Steiner and related esoteric works in A5 print, Amazon KDP, and Kindle Scribe formats. Use when a cover must reflect the actual text and remain readable in print and Kindle thumbnails.
---

# Esoteric cover production

Read `references/cover-manifest.md`. Verify title, subtitle, author, GA number, dates,
and thematic evidence before generating artwork. Never invent metadata or use generic
esoteric symbolism when the source supports a more specific visual language.

Artwork generation and deterministic typography are separate stages. Generate or edit
the text-free artwork, then compose exact lettering and dimensions with a repeatable
layout. Use Philosopher when the edition specification calls for it.

Default cover layout: lead with the title, with no author line above it.
Center the author's name on the last footer line, in the same type size and
weight as the cover's secondary metadata line. Keep the title prominent and
check that the small author line is still legible in the Kindle thumbnail.

The background follows the design and subject. White is acceptable; dark or colored
grounds require an explicit visual rationale and must survive grayscale conversion.

Produce distinct outputs when aspect ratios differ:

- A5 print: 148 × 210 mm at 300 DPI.
- Amazon/KDP cover: 1600 × 2560 pixels unless current requirements say otherwise.
- Kindle Scribe fullscreen derivative: 1860 × 2480 pixels for the established Reader device profile.

Validate exact text, safe margins, thumbnail readability, grayscale conversion, a
16-level grayscale preview, and filenames containing the GA number when applicable.
Save the manifest and artwork provenance beside the release assets.

