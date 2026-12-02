# Reader project standing instructions

These instructions apply to every task in this project.

## Evaluate effort before work

- Before starting substantive work, assess the task's complexity, uncertainty, and risk, and choose an appropriate reasoning effort and verification depth.
- Reassess when the scope or difficulty changes. Use lighter effort for routine steps and deeper effort for difficult translation, source reconciliation, completeness checks, and document integrity problems.
- Distinguish an assessment or recommendation from an actual model or effort-setting change; do not claim a setting changed unless it was changed through an available control.

## Working conventions

- Read `docs/agent-notes.md` before building or changing editions, the toolkit, or Word documents. It covers the public-repo rules, .docx generation and verification, Word automation, and rsarchive.org quirks.
- Record conventions that anyone could reuse there, and private context (identities, local paths, project state) in the private overlay's memory.

## Diagram captions

Whenever a diagram contains German text, include an English caption directly beneath it that translates its labels and any other German wording. Include the caption each time the diagram appears.

## Portable capabilities

- Repository-scoped capabilities live in `.agents/skills/`; see `docs/capabilities.md` for the map from user requests to skills and existing Reader commands.
- Skills coordinate the existing `rsarchive` and `ocrbook` packages. Do not duplicate package logic inside a skill or replace a tested command with an ad hoc script.
- Keep reusable instructions, schemas, and generic code in the public repository. Keep copyrighted texts, translation decisions, cover artwork, dictionary contents, and volume-specific edit data in the private overlay or another ignored working path.
- Run project commands through `uv run` and use the existing verification commands described in `docs/agent-notes.md`.

## Maintain the translation dictionary

- Consult the project's anthroposophical German dictionary whenever relevant to translation, terminology review, or corrections.
- Canonical editorial dictionary: `.private/dictionary/Anthroposophy German Dictionary.xlsx` in the private overlay (see `docs/agent-notes.md`).
- The compatibility CSV at `.private/dictionary/Anthroposophy German Dictionary - Overview.csv` is a generated/interim export. `~/Downloads/Anthroposophy German Dictionary - Overview.csv` is a symlink to that CSV for older scripts. Do not treat either CSV path as the editorial source of truth.
- Use the `Senses`, `Examples`, `Sources`, and `Forms` sheets as designed. Add distinct contextual meanings as separate sense rows and store every attested passage in `Examples`.
- Cite Steiner works by GA number (including any suffix) and title. Use a bare filename for file-based sources when needed. Keep local filesystem paths out of dictionary data and releases.
- Incorporate relevant, source-supported additions and corrections into the workbook as part of the same task, rather than leaving them only in a report or temporary copy.
- Agents may create imported, candidate, or provisional records. Do not create or change a record to approved without explicit review.
- Ask the user instead of guessing when the meaning, preferred translation, or suitability of a dictionary change is uncertain. Do not record an unconfirmed interpretation as settled terminology. Continue unrelated work while awaiting clarification when possible.
- Preserve valid existing meanings and add contextual qualifications for sense-specific translations. Do not replace every occurrence or overwrite a general definition on the strength of one passage.
- Clearly state if the dictionary cannot be accessed or updated. At handoff, state whether it was updated and briefly identify any changes or pending questions. Never claim an update without verifying the saved workbook.
