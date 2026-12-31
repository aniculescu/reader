---
name: steiner-visual-assets
description: Acquire, restore, translate, reconstruct, or animate Steiner sketches, blackboard drawings, diagrams, ornaments, and other publication visuals, and make a volume's blackboard-drawing PDF (print, or the reMarkable Paper Pro edition with cover and English keys) from a GA number or from supplied images plus context. Use for visual assets where source geometry, labels, colors, or directional forces must be preserved.
---

# Steiner visual assets

Choose the operating mode: acquisition, restoration, label localization, reconstruction,
vector ornament, motion study, or a board PDF. Use `rsarchive images`, `tafel-pdf`,
`ocrbook` figures, and existing private scripts where applicable.

- Preserve the source as an immutable reference.
- Do not invent colors, labels, numbers, shapes, or symbolic relationships.
- Extract and verify all labels before replacing them.
- Preserve geometry, line endpoints, numbering, spatial relationships, and directionality.
- When illustrating a verbal description, distinguish source-supported elements from interpretive rendering choices.
- Keep human figures non-gendered when the source does not specify gender.

Validate at the final print or screen size. Save a source image, transcription or label
table, transformation notes, and the final asset. Generated or copyrighted assets remain
in the private overlay or ignored work paths.

## Board PDFs (Tafeln)

`rsarchive tafel-pdf` makes the PDF; the skill decides what goes into it. Two layouts:

- `--layout print` (default): `rsarchive_tafeln/tafeln_GA<n>.pdf`, one print page per
  board with its lectures. Several volumes may share one file.
- `--layout paperpro`: `rsarchive_tafeln/GA-<n>.pdf`, one volume, for the reMarkable Paper
  Pro in portrait. A Philosopher-set cover (GA number, title, subtitle, a black
  "Blackboard Drawings" band), then per board a header (board, GA, lecture; date, place,
  book), the photograph across the page, and beneath it the English key as a list of
  `German : English` items. Text stays 100 pt
  clear of the tablet's toolbar edge. It needs `Philosopher-Regular.ttf` and
  `Philosopher-Bold.ttf` in a font folder or `--font-dir`.
- Photographs: `--enhance epaper` (the paperpro default) is for e-paper, colour or
  greyscale. The paper becomes a neutral dark grey and the chalk full-bright, and the
  colours get stronger without any hue moving. `--enhance print` (the print default)
  keeps the paper's tone; `none` leaves the photograph as it is. A light-ground photograph
  falls back to `print` by itself. A stained, creased or unevenly lit sheet can come out
  worse under `epaper` (streaks, faded writing, blotches) in ways the code cannot detect;
  give that board `"enhance": "print"` in the context.

The input is either a GA number, or images the user supplies together with context
(which lecture each board belongs to and what it shows). Both go through one context
file; the schema is in the docstring of `rsarchive/tafelpdf.py`.

1. **Gather every board.**
   - From a GA number: `rsarchive images --ga N --out-dir rsarchive_tafeln`. It downloads
     the boards and merges each board's lecture rows into `GA<n>/metadata.json`, keeping
     any fields added there by hand. Lecture pages do not always link every
     board, so request the gaps and the next number past the last
     (`/Lectures/GA{n}/German/images/{n}-T{NN}.webp`). A 200 from rsarchive.org is an
     unlinked board; a mirror that answers 200 to everything proves nothing. Give an
     unlinked board's lecture in `metadata.json`, with a note on the evidence.
   - From supplied images: keep the files as they are and name them in the context's
     `boards` (`image`, relative to the context file), with `lecture`, `date`, `place` and
     `book` where the sources cannot supply them. No download or catalog is needed.
2. **Tie each board to its lecture**: the catalog, the date written on the board, the
   German edition's "Tafel N" margin notes, and the lecture text that describes the
   drawing. When editions disagree, name the edition whose lecture should head each page
   in the context's `edition`.
3. **Write the English keys**, which serve as the board's caption:
   - Make the translations a list (context `boards.N.key`), one `[German, English]` pair
     per word, label or verse line, in the board's reading order. It is set as
     `German : English`, one item per line. Take the German from the printed edition
     where the board's writing is unclear, and keep the English of a verse line as it
     will be read, without line-end punctuation. Where English word order cannot follow
     the German line by line, pair the lines together (`line one / line two`) rather than
     reword the English.
   - Name the speaker or position of a label in parentheses on the English side
     (`force of thought (Uriel)`). Use a string item as a subheading for a group
     (`"In the circle"`).
   - Put what is not a translation in `note`, after the list: how the lecture explains
     the board, and the handwritten date. Flag illegible or erased writing rather than
     guess.
   - For a drawing with no writing, the key is a string instead of a list. Say there is
     no writing, then describe the drawing only as the lecture does ("In the lecture: …"),
     with the lecture's own colors, and give the date.
   - Check renderings against the German edition and published English translations and
     the dictionary. Record new source-supported terms as provisional dictionary rows,
     and ask the user where a rendering is uncertain or departs from a published one.
4. **Write the context file** in the private overlay (for example
   `.private/projects/ga{n}/tafeln-context.json`): `ga`, the cover `title` and `subtitle`
   as lists of lines (two title lines and up to four subtitle lines fit above the band),
   `edition`, and `boards`. Keys are translation work and never go into the public repo.
5. **Build**:
   `uv run --with pillow --with reportlab python -m rsarchive.cli tafel-pdf --layout paperpro --context <file>`
   (`--ga` is taken from the context). A long header wraps and moves the photograph down.
   The build stops when a cover line or key word does not fit the text area, and shrinks
   a photograph only when its key would run off the page. Build the print layout too when it is missing; its images are the
   reference.
6. **Verify**:
   - one cover plus one page per board;
   - pages of 509.35 × 679.13 pt;
   - no text over a photograph or off the page;
   - the headers name the intended edition;
   - with `--enhance epaper`, compare each board with the print PDF for anything the
     darker paper swallowed (faint strokes, a colour the lecture names) and for any hue
     that changed, and set `"enhance": "print"` on a board that came out worse.
     Simulating colour and greyscale e-ink (lower saturation and contrast, fewer levels)
     shows whether the colours stay apart.

   Render every page and look at it.
7. **Register the volume** in the catalog if it is new, including boards no lecture page
   links (docs/agent-notes.md, "Registering a volume in the catalog").
