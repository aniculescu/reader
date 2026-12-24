---
name: steiner-translation-editorial
description: Translate or editorially revise Rudolf Steiner material by aligning German sources with English witnesses, adjudicating corrections, preserving terminology decisions, and checking source completeness. Use for substantive translation work, not a casual phrase translation.
---

# Steiner translation editorial

Read `AGENTS.md`, `docs/agent-notes.md`, the current dictionary, and
`references/correction-ledger.md`. Preserve the supplied master and create a new version.

## Modes

1. New translation from a German source.
2. Comparative audit of German and English witnesses.
3. Integration of an explicitly adjudicated correction ledger.

## Workflow

- Identify exact source and translation witnesses and record checksums or stable URLs.
- Align by lecture and paragraph; do not rely only on paragraph counts.
- Consult the dictionary before deciding technical terminology.
- For a final terminology pass, look up both sides of a disputed distinction in the German and the dictionary. Trace their recurrence through the lecturer’s example and its conclusion. Preserve distinct source terms where one English rendering had collapsed them, and compare each new ledger entry against the last reviewed edition.
- Separate transcription defects, omissions, semantic mistranslations, terminology choices, punctuation, and stylistic proposals.
- In a meaning review, align numbered paragraphs across the cycle and check adjacent paragraphs before recording an omission. Use sentence similarity, clause length, and differences in negatives or technical terms to locate candidates. Decide each reading from the German in context, checking the English comparator for speaker changes, grammatical roles, and repeated distinctions between faculties. Track every changed occurrence using a stable ledger ID.
- Keep uncertain German readings and withheld corrections explicitly qualified.
- Never promote a dictionary sense to approved without explicit review.
- Apply only approved corrections and anchor edits to expected source text or hashes.
- Verify the new master word-for-word against the source coverage, then run its document integrity checks.
- In a transcription pass, check names, regnal numbers, dates, fractions, units, and damaged clauses across the full cycle. Inspect the printed German page for easily confused glyphs. Record omissions or divergent readings in the comparison translation alongside the chosen reading. For an annotated master, compare the lecture text with note markers included before and after applying the ledger, so an edit across Word runs cannot silently shift a marker.

Produce the new versioned master, correction ledger, unresolved-reading report,
completeness report, dictionary candidates, and an audit record naming every witness.

