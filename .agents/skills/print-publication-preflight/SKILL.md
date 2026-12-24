---
name: print-publication-preflight
description: Prepare and preflight Reader editions for print PDF delivery, including A5 and Amazon KDP-oriented output. Use for trim, margins, page geometry, embedded fonts, image resolution, contents pagination, and rendered proof inspection.
---

# Print publication preflight

Treat the approved DOCX as the publication source. Render through Microsoft Word with
`uv run rsarchive word-pdf`; do not use LibreOffice as proof that Word accepts the file.

Verify trim size, page count, inside and outside margins, gutter, headers and footers,
page numbers, blank-page policy, contents pagination, image resolution, grayscale
behavior, font embedding, clipped or out-of-margin text, and the printer or KDP profile
requested for the edition.

Do not silently resize an interior or cover to a different aspect ratio. Record the
target profile and produce a preflight report with pass, warning, and failure findings.


## Contents links in Word PDF proofs

When the DOCX links target the right lecture headings but the Word PDF opens the
following lecture and the last link has no destination, test paired bookmarks on
a proof copy. Enclose each heading's text in two nested bookmarks spanning the same
runs. Give the outer bookmark a unique ordinary name and the inner bookmark the
original contents target name. Use unique numeric IDs and matching end tags in
reverse order. Keep the contents links aimed at the inner bookmark. Render in Word
and use Reader's linked contents check to verify every label, destination and
printed folio after final pagination. Apply the change only when it passes on the
edition being proofed.
