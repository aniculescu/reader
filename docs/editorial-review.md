# Local editorial correction review

`scripts/editorial_review_server.py` presents a correction ledger as a local
review page. It reads an items JSON file and appends every saved decision to a
JSONL file. The latest event for an ID is its active status and comment. The
server binds only to `127.0.0.1`; no external service is involved.

Keep volume-specific passages, decisions, and source references in an ignored
working directory or the private overlay. The generic server and HTML page
belong in the public repo.

Run from the Reader repo:

```sh
uv run python scripts/editorial_review_server.py \
  --items temp_translations/VOLUME/review-items.json \
  --decisions temp_translations/VOLUME/review-decisions.jsonl \
  --port 8765
```

Open `http://127.0.0.1:8765/`. Reviewers can search or filter items, enter a
comment, approve, reject, return an item to pending, and export the current
decision set as JSON. The exported JSON is a convenience snapshot; the JSONL
file is the durable history. Do not apply corrections merely because the page
contains a proposal. Apply only items whose latest status is `approved` and
check their comments for alternative wording.

The items file is a JSON object with `title`, optional `description`, and an
`items` array. Each item requires a unique `id` and may provide `title`,
`category`, `locus`, `german`, `current`, `proposed`, and `rationale` strings.
No source text is built into the generic app.

## Catalog review

The same server reviews proposed catalog entries (references, theme tags, document
links and volume subjects):

```sh
uv run python scripts/editorial_review_server.py --catalog
```

Open `http://127.0.0.1:8765/catalog`. A tab bar links it to the word choices; add
`--items` and `--decisions` to load a set. Unlike wording decisions, which only
go to the ledger, a catalog decision is written to `catalog.db` immediately, and can be
set back to proposed. The status list also shows approved, rejected or all entries, and
the "By volume" tab
gathers each volume's subjects and themes, split into books (GA 1–28), articles (29–46)
and lectures (51–354). Elsewhere each card opens a panel of the themes and subjects its volume already has. A reference with no target cannot be approved: give it a GA or a
lecture id. To add a subject to a volume, or a theme to some of its lectures, use the form at the
foot of its "By volume" card (type the GA number to open a volume that has nothing
yet). Hand additions are saved as approved. A book takes
subjects only; each shows the chapter or part its evidence names, or "Whole book". Afterwards refresh the public snapshot with `uv run rsarchive catalog dump`.
