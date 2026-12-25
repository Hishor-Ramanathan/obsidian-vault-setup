---
name: ingest
description: Turn files dropped into the vault's Inbox/ into notes - typed pdf/pptx/docx/epub become source notes, handwritten GoodNotes PDFs are transcribed verbatim, FineNotes scratch-pad pages each become a note with its own notebook. Use when the user asks to ingest, process the inbox, import course material or GoodNotes notes, or invokes /ingest.
---

# Ingest

The script does the mechanical part; you do the reading. It never calls an LLM.

## Steps

0. **Where notes go.** `Inbox/x.pdf` → `Pre-Processed/`. `Inbox/BWL/x.pdf` → `Projects/BWL/`
   with `project: "[[BWL]]"` already set; the subfolder must match a `Projects/` folder. Give
   course files a unique, telling name first (`BWL 03 Folien Wertschöpfung.pdf`, not
   `Folien zum Unterricht vom 28.30. Sept.pdf`): `Sources/` is flat, a twin name collides.
   `.md` files in Inbox are the owner's captures and are never touched.

1. **Run it.**

   ```
   python .claude/scripts/ingest.py                 # default cap: 60 pages per run
   python .claude/scripts/ingest.py --max-pages 20
   ```

   It prints a JSON manifest: `written` (typed files, note already written, raw file
   already in `Sources/`), `skipped` (unchanged re-drop), `transcribe` (handwritten,
   your job), `deferred` (over the page cap, next run), `failed` (in
   `Inbox/_failed/`, read the `.log`).

2. **Transcribe each `transcribe` entry.** Read every PNG in `pages`, in order. Write
   the note at `note` (overwrite it if `update` is true):

   ```
   ---
   note_type: Transcript
   created: YYYY-MM-DD
   source: claude
   source_file: "[[<file>]]"
   source_hash: <source_hash>
   project:
   tags: []
   ---

   ## Page 1
   ...
   ```

   - **Verbatim.** German stays German, English stays English, as written. Do not
     fix, translate, summarise or tidy.
   - `[?]` for a word you cannot read. Never guess silently.
   - A drawing or diagram gets one line: `> [!ai] Diagram: <what it shows>`. If it
     carries an idea worth seeing (model, flow, matrix — not a doodle), save the page:
     `python .claude/scripts/ingest.py --figure "<file>" <page> "<Concept> - <what>"`
     and embed `![[<Concept> - <what>.png]]` under that line. Typed PDFs work too
     (pptx does not). Only diagram pages, never every page: images land in git and Sync.
   - One `## Page N` per page, even when a page is empty.
   - Write `<\%` for any literal `<%`, or Templater executes it.

   Then move the raw file: `python .claude/scripts/ingest.py --finish "<file>"`. It
   refuses until the note carries the matching `source_hash`.

2b. **FineNotes notebooks** (`*.notebook.md` in `Inbox/`, e.g. his scratch pad
   `Inbox/Note/Note.notebook.md`). The script skips them; you do it by hand. Each page with
   ink is one thought and becomes one note with its own notebook, so the note can grow
   pages without shifting any other note's links:
   - Read every page: `python .claude/scripts/finenotes.py read <nb> 1 2 ...` (FineNotes
     skips empty pages). The OCR text inside the file is unreadable; use the PNGs.
   - Ask him before dropping a page (a lone heading, a blank page); delete only on his yes.
   - Per page, **last page first** (moving shifts the numbers of the pages after it):
     `python .claude/scripts/finenotes.py split <nb> <page> "<Title>" Notes/Notebook`.
     It moves the page with FineNotes' own "move to new notebook" (undo works in the app)
     to `Notes/Notebook/<Title>/<Title>.notebook.md`. The scratch pad keeps a blank page.
   - `<Title>` = his own heading on the page; no heading → a few of his words, and say so
     in the report so he can rename it.
   - Write `Notes/<Title>.md`. It is his thought, so `Notes/`, not `Pre-Processed/`:

     ```
     ---
     note_type: Fleeting Note
     created: YYYY-MM-DD
     source_file: "[[<Title>.notebook]]"
     description: Handschrift-Transkript FineNotes, Seite 1, wörtlich (Fehler belassen)
     tags: []
     ---

     ## Page 1

     ![[<Title>.notebook#page=1]]

     <verbatim transcript, same rules as step 2>
     ```

   - Never touch a notebook outside `Inbox/`, and ask "Bist du gerade im Notebook?" first:
     writing while he writes on the tablet makes a Syncthing conflict copy.

3. **Tag and link** every note from `written` and `transcribe`:
   - `tags:` only from `System/Tags.md`. A tag that is missing goes into the report
     as a proposal. Never add it to the note or to `Tags.md`.
   - `project: "[[<Hub>]]"` only if that hub note exists. Otherwise propose it in the
     report.
   - `description:` one line on what kind of file it is and what it covers ("Folien
     Block 3: Wertschöpfung, KPIs"), so search and RAG know what is inside. A label,
     never a summary of the content: the owner writes his own notes.

4. **Rebuild the index.** `python .claude/scripts/wiki_index.py`

5. **Report**: notes written or updated, deferred and failed files (with the log's
   reason), proposed tags and projects.

## Ownership

You may edit only notes with `source: claude`. A note without it is the owner's: add
links to it at most. The script enforces this for its own writes (fails the file
instead of overwriting). Never write under `Journal/`.

Never delete anything in `Sources/`. It is git-ignored, so nothing would undo it.
