---
name: pdf-notebook
description: Turn lecture PDFs into editable FineNotes notebooks with FineNotes' own "New notebook from PDF" import, filed in the right module. Use when the owner says which PDF goes where ("mach 12 X.pdf in Mensch KI", "import these slides into <Modul>", "PDF zu FineNotes"), or invokes /pdf-notebook.
---

# PDF to FineNotes notebook

He names the PDFs and the module. No text extraction, no source notes: only FineNotes' import,
so the pages are PDF backgrounds he writes on.

## Steps

1. **Find the PDFs.** Usually in `Inbox/` (or `Inbox/<Module>/`). Partial names are fine
   ("10 und 11" -> `10 *.pdf`, `11 *.pdf`). Ambiguous or missing -> ask, one line.
2. **Find the module.** A folder in `Projects/` whose name matches his words
   ("Mensch KI" -> `Projects/Mensch, KI und Automation`). Notebook folder: the subfolder that
   already holds the same kind of material (slides -> `Folien/`, readings -> `Lesematerial/`).
   Unsure which -> ask.
3. **Move each PDF to `Sources/<Module>/`** (same name as the `Projects/` folder; create it if
   missing). Do this first: the notebook keeps pointing at the PDF where it lies at import.
   Never overwrite a PDF already there -> ask.
4. **Import** (Obsidian must be open on this PC):
   ```
   python .claude/scripts/finenotes.py pdf "Projects/<Module>/<Folien>" "Sources/<Module>/<a>.pdf" ["Sources/<Module>/<b>.pdf" ...]
   ```
   Each PDF becomes `<folder>/<stem>/<stem>.notebook.md` on his yellow squared paper.
5. **Check** `python .claude/scripts/finenotes.py pages <notebook>` equals the PDF's page count.
6. **Report** in two lines: notebook paths + page counts. No commit unless he asks
   (the daily backup takes it).

## Pitfalls

- A notebook folder with that stem already exists -> stop and ask, never import twice.
- `Sources/` is git-ignored and synced by Syncthing: that is how the tablet gets the PDF.
- Eval fails with "is Obsidian open?" -> tell him to open Obsidian, then rerun step 4 only.
