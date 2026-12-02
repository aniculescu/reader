---
name: scholarly-edition-builder
description: Assemble an annotated or source-critical study edition from an approved text, Steiner concordance passages, editorial notes, illustrations, and provenance records. Use for source-critical editions and for annotating a Reader lecture DOCX from German contents and notes, through final Word pagination.
---

# Scholarly edition builder

Keep primary text, Steiner passages, editorial explanation, and source-critical notes
visibly distinct. Do not replace source passages with summaries when the edition calls
for the passages themselves.

Use `rsarchive.apparatus`, `rsarchive.compilation`, the catalog, and the relevant private
edition data. Keep reusable assembly mechanics public and volume-specific text, anchors,
and decisions private.

## Required artifacts

- Edition brief and evidence hierarchy.
- Approved base text and immutable source witnesses.
- Passage concordance with exact citations.
- Apparatus or annotation records with stable anchors.
- Rights and provenance notes for included material.

Build a candidate, verify note anchors and source coverage, then pass the candidate to
the appropriate DOCX or EPUB production capability. Never regenerate a hand-reviewed
edition from scratch when an edit chain exists.

## When annotating a lecture volume

- If the baseline is still being built, prepare the apparatus separately. Apply it to a copy of the finished baseline and verify the source revision again before publishing.
- For a foreword or other excerpt, let the specified source pages determine its extent even when the published translation is longer. Retain marked omissions and identify the excerpt. Follow the [translation and editorial workflow](../steiner-translation-editorial/SKILL.md) for alignment.
- A chart can come from a different edition than the lecture text. Credit the edition that actually supplies it and use the [visual asset workflow](../steiner-visual-assets/SKILL.md) for reconstruction.
- Use [DOCX production](../docx-book-production/SKILL.md) and [print preflight](../print-publication-preflight/SKILL.md) for the proof. Include separately listed forewords and parts when checking contents destinations.
