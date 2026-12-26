---
name: steiner-topic-compilation
description: Build a reviewable topic-based reading sequence from Rudolf Steiner works and related authors, then assemble an annotated DOCX after the user reviews the selection.
---

# Steiner topic compilation

Use this skill when the user names a topic and wants a curated collection of Steiner books, lectures, essays, or articles. Read `AGENTS.md` and `docs/agent-notes.md`. Use `steiner-research-concordance` for bibliographic research and `scholarly-edition-builder` plus `docx-book-production` when assembling the document.

1. Search `catalog.db` and the user's authorized local editions first, then check authoritative online bibliographic sources. Verify GA numbers, lecture dates, edition or translator, and topic relevance. Keep variant English terms searchable without silently rewriting source wording.
2. For every Steiner GA volume examined, ensure a `volumes` row exists. Record a proposed `volume_subjects` judgment when the work itself supports the named subject; identify background treatments in the approach note and leave merely comparative works untagged. Link any verified local DOCX or EPUB in `volume_documents` by library key, relative path, checksum, and coverage role. Never put book or lecture text in the catalog. Keep volume-specific judgments and local paths out of the public dump.
3. Test each proposed chapter or lecture against the named topic. A mention of a surrounding epoch, person, or event is not enough by itself. Draft a source list that distinguishes sustained direct treatments from background and comparison. For each item give the precise chapter or lecture, its contribution and viewpoint, source and edition, and whether a usable local text is available. Prefer continuous chapters or lecture runs when their parts remain relevant; explain any omissions in a cycle.
4. Look for related authors through passages where Steiner discusses their specific works. Place those works after Steiner's bridge material and distinguish their own views from his. Do not imply Steiner endorsed authors who wrote after him.
5. Ask the user to review the proposed selection and order before producing the final DOCX. Resolve requested changes; then assemble the annotated document from authorized local or rights-cleared source texts. Do not reconstruct absent passages from snippets. Record the edition used, source trail, and any gaps. Apply the Reader's DOCX and completeness checks before delivery.

For a bibliography-only request, stop after the reviewed source list. Keep all source-specific evidence in the private working area; put only reusable workflow changes in the repository.
