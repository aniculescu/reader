# GA 130 cover template

Place a text-free illustration and a YAML cover manifest in
`temp_covers/GA-NNN/` (for example, `GA-130/` or `GA-090a/`).
Keep original artwork and provenance private. The template sets the typography,
artwork area, ornamental rules, and footer; it does not generate the illustration.

~~~yaml
schema_version: 1
work:
  ga: "130"
  title: "Esoteric Christianity and the Spiritual Guidance of Humanity"
  author: "Rudolf Steiner"
  dates: "1911–1912"
  secondary_metadata: "TWENTY LECTURES AND THREE SETS OF NOTES"
artwork:
  source_file: "rose-cross.png"  # relative to the manifest
  trim: {threshold: 198, padding: 3}  # optional; omit for already framed art
design:
  font_family: "Philosopher"
  title_lines: ["ESOTERIC", "CHRISTIANITY", "and the Spiritual", "Guidance of Humanity"]
~~~

`title_lines` is optional; without it, the generator wraps the title and adds the
optional `work.subtitle`. Use one to four lines. Four reproduces the GA 130
hierarchy (two large lines and two smaller lines). The optional `outputs` mapping
can override the generated filenames using the keys `a5_print`, `a5_png`,
`amazon_kdp`, `scribe_fullscreen`, and `sixteen_level_thumbnail`. Add metadata
sources and artwork provenance to the manifest and record review after checking the
output. The generator does not mark visual checks as passed.

~~~sh
uv run --with Pillow --with reportlab --with PyYAML python -m rsarchive.covers /path/to/cover-manifest.yaml --out-dir /path/to/proofs
~~~

The renderer expects Philosopher Regular and Bold fonts in `~/Library/Fonts`;
use `--font-dir` if they live elsewhere. It produces A5 print PDF and 300 DPI PNG,
1600 × 2560 Kindle/KDP JPEG, 1860 × 2480 Scribe JPEG, and a 16-level grayscale
thumbnail. Repeat `--format` to generate just the specified outputs. Files are
written beside the manifest unless `--out-dir` is set. Existing covers are not
overwritten unless explicitly requested with `--replace`.

## Which cover EPUB uses

For a GA, keep its default Kindle/KDP JPEG directly in `GA-NNN/`, with the GA
and Kindle or KDP in the filename. EPUB build tools look there first, then check
legacy loose files at the root of `temp_covers/`. They prefer a 1600 × 2560
ebook cover and exclude print, Scribe, previews, and multi-volume compilations.
Keep alternate editions in subfolders; pass `--cover /path/to/image.jpg` when
building one of those editions or when specifically targeting Scribe. Cover
lookup changes do not alter already exported books.
