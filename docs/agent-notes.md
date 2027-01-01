# Agent notes

Working conventions for anyone, human or AI agent, who builds editions or changes the
toolkit in this repo. Run everything through the uv project (`make setup`, then `uv run …`; Python
3.12): the system `python3` is too old. `AGENTS.md` holds the standing instructions and points here. These
notes record the reasons behind them, learned the hard way.

## The repo is public

- Never commit published translations, lecture texts, or per-book edit data. `rsarchive/catalog/dump.sql` leaves the text columns out (`db.CONTENT_COLUMNS`) unless `with_content=True`. `catalog.db` keeps them and is ignored.
- Per-book edition scripts embed translation text, so they are ignored: `scripts/*ga170*`, `*ga115*`, psychosophy and others. Code that generalizes goes into `rsarchive/`, which is public. The per-book edit data (passages, notes, anchors) stays in ignored files and is fed to that code.
- If a `.private/` folder exists, it is a private overlay repository. It versions the ignored files in place and is used through `git private …`; see `.private/README.md`. It holds the project's agent memory and the translation dictionary.
- Commits use the owner's personal identity, never a work identity.

## Building .docx editions

**Generate correctly; don't repair afterwards.** `rsarchive/docxpackage.py` is the only way to write a package:
- `add`/`put` place WordprocessingML children at their `wml.xsd` position;
- `adopt` brings a part across from another package with its relationships and content types;
- `write`/`repackage`/`verify` refuse output with defects that the write introduced, compared with the `baseline` source.

So:
- create `w:` elements with `docxpackage.add`/`put`, never with `SubElement`/`append`/`insert(0)`;
- start from one package and `adopt` parts into it, never union two zips;
- never set `updateFields`;
- write with `docxpackage.write(path, parts, order, baseline=SOURCE)`.

**Verify every export three ways:**
1. `uv run rsarchive docx-check FILE…` lists the package defects Word rejects.
2. Schema-validate with the docx skill's `validate.py` under Python 3.12 (`uv run --python 3.12 --with lxml --with defusedxml …`).
3. Open it in **Microsoft Word**, not LibreOffice, with `uv run rsarchive word-pdf FILE`, which renders a copy to PDF. LibreOffice renders files that Word refuses (child order, orphaned parts, missing relationships), so a good LibreOffice render proves nothing.

The GA 10 A5 export (2026-12) showed another failure mode: `ElementTree` serialized
`styles.xml` without namespace declarations still named in `mc:Ignorable`. Word
reported “Styles 1” as unreadable even though the XML parsed and LibreOffice
rendered it. `docx-check` now rejects undefined `mc:Ignorable` prefixes. Preserve
the part's namespace map when rewriting styles or other markup-compatibility parts,
and run an Open XML SDK validator after a package edit as well as the checks above.

**Check completeness against the source, word for word.** Block or paragraph counts hide losses. The GA 90a build (2026-11) passed every package check, yet 619 words across 33 lectures were missing until its text was compared with the 81 source pages.

**The normal template.** `templates/print-template.docx` is the versioned source of the print layout. Edit it in Word straight from the repo. Then regenerate `templates/print-template.styles.md` (`rsarchive/templatesummary.py`) and run `rsarchive/tests/test_template.py`, which fails on a stale summary, a package defect, local paths or an attached template. Commit both files together. Never re-attach a Word user template, because Word records a local path when you do. The layout `rsarchive/docxbuild.py` produces:
- New GA lecture documents use this template by default. Lecture openings follow the centered GA 183 and GA 105 layout: 24 pt Heading1, optional LectureTheme from the source contents, a 10 pt Subtitle position line ("The Nth of K lectures in GA-n: *Title*."), a 12 pt LectureDate line in SubtleEmphasis ("September 28, 1903 in Berlin"), then the lemniscate ornament.
- Contents: one bold entry per lecture with its date (`--toc`), linked to a bookmark on the lecture's heading, with a dot leader to the page number at the right margin.
- Page numbers come from Word's own render: `--toc-pages` at build time, or `contents-pages FILE` afterwards. It re-renders until the numbers stop changing.
- Every lecture's Heading1 carries `pageBreakBefore`; no separate break paragraph precedes it. A break paragraph spills onto the next page when the previous lecture fills its last page exactly and leaves a page blank but for its folio (GA 201's full contents page; GA 210's Twelfth Lecture). A blank-page check must therefore treat a page holding only a page number as empty.
- Without `--toc` or `--cover`, chapter one is the first paragraph, on page 1: the builder drops the template's blank paragraph and chapter one's `pageBreakBefore` (`drop_leading_break`). A contents page or cover added later restores the break.
- Lectures are in date order. `--volume-order` keeps the GA index's order instead, for volumes whose printed editions put lectures out of date order (GA 210 ends with Mannheim, 19 January, and Wrocław, 1 February).
- Tables: `TableGrid` tables, full text width, header row bold and repeated.
- Template merges can overwrite the ornament (`media/image1.png`) with a book's own image1. Check it.

**Diagram captions.** A sketch with German labels gets an English caption directly beneath it (`AGENTS.md`). Add it with a per-volume script in the private overlay, as for GA 201 and GA 210: keep the drawing with its caption (`keepNext`), set the caption in 10 pt italic, take the wording from the edition's own text and check it against the German, and record the terms in the dictionary. In the word-for-word check afterwards, the caption words should be the only additions.

**Edit chains for a finished edition.** A hand-reviewed export is never regenerated from scratch. Each correction is its own script that:
- rebuilds from its own one-time backup;
- writes a candidate and verifies it;
- refuses to `--publish` if the export changed since its backup.

New edits get a new script that imports the shared helpers. Don't re-run an earlier link of the chain.

Before extending a delivered edition, compare the current on-disk DOCX with the last
delivery. A Word save can renumber relationships and split runs without changing the
lecture text. Preserve that current version and inspect its actual ornament image
relationship; the template's `rId11` is not guaranteed in a Word-resaved export. If the
owner has the source open, produce a separately named expanded edition rather than
overwriting it.

## Driving Microsoft Word (AppleScript)

The owner works in Word alongside these sessions. A script once took `active document`, which turned out to be the owner's own open book, and closed it.
- Before opening, record which documents are already open. Only save or close documents your script opened.
- Never fall back to `active document`. If the target isn't found, stop and report.
- Reader gives each proof copy a unique name in `temp_translations/ReaderProofs/WordExchange`. macOS hands that copy to Word through Launch Services. Word exports the PDF into the same folder and Reader moves it to the requested output. The exchange folder is reused so its file-access grant applies to later renders. Pass `--work-dir` to choose a different parent folder for standalone exports.
- If Word shows "Grant File Access" on the first export, select the dedicated `WordExchange` folder. If the command has timed out, cancel the expired dialog and retry. A `~$` lock file next to a document means Word still has it open.
- In Markdown editions with a Reader contents list, the proof copy uses the contents bookmark for body links to the same heading. Word's scripted PDF export can misplace links to Pandoc's surrounding section bookmarks. The source DOCX keeps its original bookmarks and links.

- In RSArchive builds (GA 201, GA 221's original export, 2026-12), Word's PDF gives each contents link the *next* entry's destination. Link 1 lands on lecture 2, and the last link's `/Dest` is `null`, so PyMuPDF lists one link fewer. The docx's anchors are correct and the printed numbers agree with the render. Moving the heading break (`pageBreakBefore`), renumbering bookmark ids from 0, collapsing the bookmark or placing it before the heading, using a visible bookmark name and dropping `w:history` all left the shift in place. A Markdown edition's links (the Schiller letters) land correctly, and the RSArchive exports above failed the linked check with a single bookmark. GA 201's illustrated proof passed with two nested bookmarks spanning the same heading text. Keep the original target name on the inner bookmark and give the outer bookmark a unique name. See the print-publication-preflight skill and verify the result with Word on each edition.

`rsarchive/wordpdf.py` (`word-pdf`) follows these rules. Use it rather than writing a new script. Quirks of the installed Word, for anything it doesn't cover:
- `full name of d` and `document "x.docx"` (by name) return `missing value`.
- Find the target by index: loop `repeat with i from 1 to (count of documents)`, put `name of document i` and `(path of document i) as text` into variables, compare those, and remember the index. Then `save as (document hit) file name … file format format PDF` and `close (document hit) saving no`. Use an HFS text path for the PDF (`(POSIX file pdfPath) as text`).
- Don't compare a document reference with `missing value`; it misfires. Don't inline `(path of d as text)` inside an `if`.
- `before` is reserved and can't be a variable name.
- Current Word dictionaries also make `current date`, `waitFor`, and Standard Additions' `do shell script` fail while the render script is compiled. Launch the uniquely named proof copy from Python with `/usr/bin/open -g -a /Applications/Microsoft Word.app`, then keep AppleScript limited to locating, saving, and closing that copy.
- Listing documents right after `open` can fail with "doesn't understand count". Wait and retry.
- Resolved comments can still reserve a gray balloon margin in PDF output even when `print revisions` is false. On the uniquely identified proof document's own window, set `show comments` and `show revisions and comments` to false and `revisions view` to `revisions view final` before exporting. Do not change the owner's other windows.

## rsarchive.org

- GA folders are zero-padded to three digits: `GA090a`, `GA054`. Pass `--ga 090a`, because `--ga 90a` gives a 404.
- A GA index lists every translation of every lecture. `--edition <dir>` (e.g. `SOL2024`) keeps one translation and numbers its lectures within that edition. A lecture the index left without a city takes it from the same-date rows of the other translations.
- SOL writes mathematics as MathJax (GA 295): `\(…\)` inline and `$$…$$` displayed, some of the displayed ones outside any `<p>`. The parser keeps those and turns the simple LaTeX into Unicode text (`a · a = a²`, `(K · P · T)/100`). A new command (`\sqrt`, nested fractions) would come through as code, so search a built volume for backslashes.
- On a lecture page, everything inside `div.contentBegins` is the lecture's own content. The parser keeps all of it there: short numbered paragraphs, tables, `<figcaption>` legends, `<h4>` labels such as "From the Q&A section", and paragraphs whose opening `<p>` the source lost. The chrome filters (the 40-character rule, the boilerplate pattern) apply only outside it.
- The source has defects of its own, e.g. a paragraph replaced by "[Error: DeepL copy failed]". Report them; don't paper over them.
- Some SOL pages leave a `<p>` unclosed or close it with a mangled `p>` (GA 212: eight pairs of paragraphs ran together). Inside `div.contentBegins` the parser ends such a paragraph at the next `<p>`, as HTML does. Check paragraph-number continuity as well as word counts: the merged pairs lost no words.
- Some Completion Press pages (GA 96) set a verse directly in `<blockquote>`, with no `<p>`. Inside `div.contentBegins` the parser gives such a quotation its paragraph; before that fix, six GA 96 verses were silently dropped. A footnote inside a verse (ten in GA 96 and 97) stays a footnote: the verse block carries `runs`, and its `lines` hold only the verse text. Before that fix the note's text was printed as the verse's last line.
- Lists (`<ol>`, `<ul>`) were dropped wherever they stood, because the paragraph walk reads only `<p>`. GA 121 lost three short lists (the members of man, the hierarchies) and GA 11 lost each chapter's closing summary (nested, numbered I, II, …). Inside `div.contentBegins` each item now becomes a paragraph that starts with the number a browser shows (`I.`, `1.`, `a.`, `•`). Page navigation lists (Previous, Table of Contents, Next) stay out. Exports built before 2026-12-26 can lack lists, verses or verse footnotes; check a source page's `<ol>`, `<ul>` and `<blockquote>` against the export.
- When the index gives only an ordinal title ("First Lecture", "Lecture IV") and the page's `<h3>` adds a theme, the builder uses that heading as the LectureTheme (GA 210 SOL).
- Lectures of one cycle can share an index title (GA 221 prints three "Moral Motivations and Physical Effectiveness in Human Beings"). The builder and the sketch embedder tell them apart by the date line, so don't make titles unique by hand. An index title cut off mid-word ("…the Day Perso") is completed from the page's `<h3>`; otherwise the index title stands.
- Original blackboard drawings survive only from 1919 to 1924, so earlier volumes have no `{ga}-T{NN}` boards. GA 150 (1913) has none on rsarchive.org, none on its lecture pages, and no sketches in the German edition. Probe the board URLs before concluding a volume has none: rsarchive.org serves some boards (GA 229 T04–T06) that no page links.
- Many boards are linked from no page (GA 191: 9 of 14; GA 194: all 21), and a board linked only from another translation's page is missed by a build of the SOL edition (GA 204 T07). Probe both `/GA{n}/images/` and `/GA{n}/German/images/`. Place an unlinked board by the date written on it and the German edition's "Tafel N" margin notes; the two have agreed wherever both exist.
- GA 346 names its boards by lecture (`346-LL-NN.webp`), which discovery takes for neither sketch nor board. Number them as the German edition's margin notes do, attach them to the catalog by hand, and give the images in the board-PDF context file.
- A few volumes name a lecture page by its date alone (`19240905.html`, GA 346), without the usual two-digit sequence; the GA index parser reads both. GA 266/I lives at `/Lectures/GA266I/`, which the GA-number normaliser reduces to 266.
- SOL names some volumes' boards `images/Tafel_{N}.webp` (GA 221) instead of `{ga}-T{NN}`. They are Tafeln too, saved as `{ga}-T{NN}`.
- Newer SOL pages place the blackboard drawings (`{ga}-T{NN}`) inline in the text. They are still downloaded and not embedded, and the docx marks each position with an italic `[illustration: …]` line under the lecture's ⟦TEMP-TAFEL⟧ note.
- `--edition` matches the folder of each row's *book* link. Some SOL rows link the GA index itself (GA 177, GA 183), so that edition is named `GA183`, not `SOL`; the error message lists the names it accepts.
- A sketch without an explicit width prints at its web size (1 px = 1/96 in), at most 10 cm, so a 57-pixel symbol is not blown up to the full width. A sketch set directly above its label ("Fig. 13") keeps with it (`keepNext`).
- Image names: `{ga}-{NN}` is an inline sketch, which is embedded. `{ga}-T{NN}` is a blackboard drawing (Tafel), which is downloaded, not embedded.
- One GA can use the same sketch name for two drawings: GA 183's `/GA183/images/183-01.webp` and `/GA183/English/SOL/images/183-01.webp` differ. A relative `src` resolves beside the lecture page, and edition-level sketches are cached in `rsarchive_tafeln/GA{n}/<edition path>/`.
- A relative sketch link can point at a file the edition folder lacks: GA 161's Second Lecture links `English/SOL/images/161-04.webp`, which is a 404, but the drawing is at `/GA161/images/`. After rsarchive.org and the mirror fail, the downloader takes the volume folder's file of the same name and logs it. Check that it is the drawing the text describes.
- The same stem can name two drawings in different formats: GA 161's `161-03.webp` (First Lecture) and `161-03.png` (Thirteenth Lecture) differ. A converted sketch is therefore saved as `<name>.webp.png`, not `<name>.png`. The EPUB builder still names its copies `stem + ".png"`, so the two can collide there.
- Essays live under `/Articles/GA{n}/`, not `/Lectures/`. `docx --url` looks an essay up in that contents page, whose table gives No., Title, Date and Journal (rows without `<tr>`). An essay page has no `div.contentBegins`: its text is in `div.English` under an `<h3>`, with the German in `div.German`. An essay gets no "Nth of K lectures" line, and its date line names the journal ("January 14, 1893 in Die Zukunft 2, 16").
- Fetch politely (the toolkit's `fetch.polite`). Cache pages you will read more than once.

- Some local Jekyll Markdown exports contain only YAML catalogue metadata. Inspect the
  body before treating one as an English text witness. Search the corresponding local
  DOCX as well; a metadata-only Markdown file does not establish that the full English
  translation is unavailable.

## Registering a volume in the catalog

Every GA volume added to the project goes into `catalog.db` in every respect except its text:
1. Build with `docx --ga N … --catalog` (optionally `--catalog PATH`; only with `--ga`). This records:
   - the volume row, with blank title, date range and places filled in, marked curated;
   - every translation's lecture rows from the GA index: titles, dates, cities, translator, and order within that translation;
   - each translation as a `ga_volume` cycle;
   - the built edition's sketches and boards, by relative path;
   - references found in the text. The text is read in memory; lecture bodies and footnotes are never stored.

   Registering again changes nothing. Values already stored win over incoming ones, so correct a wrong stored value directly.
2. When the export is final, link it with `volume_index.attach_document(conn, ga, "exports", FILENAME, "docx", "complete", SHA256)`. Leave the status `proposed` until the owner reviews it. These rows stay out of the public dump.
3. Regenerate the public snapshot with `uv run rsarchive catalog dump`. Check that only the volume's rows changed and that the snapshot holds no lecture text and no local paths.

## Scanned books (ocrbook)

- One pipeline, one profile per book (`ocrbook/books/*.toml`). A new book needs a profile, not a new script. Its book-specific corrections go in the profile's `[clean]` rules.
- Profiles and code are public; working folders are not. Scans, OCR output and figures live in the book's workdir (`ocr-books/<name>/` is ignored; `sylva-sylvarum/` predates it).
- When changing ocrbook, rerun the two books and compare byte for byte. ocrbook/README.md "Verification" lists what must stay identical. A change that alters `conflicts.jsonl` orphans the owner's triage decisions.
- `decisions.jsonl` is the owner's editorial work: append-only, never rewritten.
- A reviewed transcription (e.g. Mosen's in `temp_translations/`) is finished work, like a hand-reviewed export. Don't regenerate it.

## Working with the owner's files

- **Before archiving or deleting anything**, show for each file the evidence that it's unused (references in code, docs, configs, data paths and ignored files; what reads it; what supersedes it) and the plan (where it goes; how to undo). Wait for approval. Prefer reversible moves. An ignored `lectures.csv` once looked dead and turned out to be the catalog's seed data.
- To-dos are GitHub issues on `aniculescu/reader`. Reference them in commits ("Fixes #5").
- The translation dictionary rules are in `AGENTS.md`.

## Reusing a volume audit

- Separate the reusable workflow from per-volume evidence. Preserve alignments, decisions, source witnesses, terminology qualifications, and validation reports in the private working area.
- Before adapting a batch script, replace hard-coded volume paths, lecture counts, and paragraph indices with explicit inputs. Anchor edits to expected source text and hashes. Do not run a prior volume’s integration or repair scripts unchanged. Use the current package-writing and verification rules above.
- Import contextual terminology into the master workbook with source records and exact examples. Keep imported or provisional status until reviewed; a prior volume’s translation does not automatically apply to another volume.
- For an EPUB, verify reading-order text against the approved document, chapter navigation, note links and return links, all illustrations and translated keys, and EPUBCheck results.
- In a finished-DOCX EPUB conversion, repeated use does not prove that an image is decorative: a genuine sketch can recur three times. Identify the actual chapter ornament from its relationship and image content, and compare every source illustration placement. Preserve continuous note identifiers and note emphasis explicitly; the current conversion defaults renumber notes per chapter and flatten note formatting. Recognize `LectureDate` as the styled date line and preserve original German verse emphasis when applying generic verse CSS.
- Regenerable page renders may be removed after explicit authorization and verification of a restorable copy. Retain a deletion manifest with hashes and restore paths, the source document, renderer information, and QA decisions.
