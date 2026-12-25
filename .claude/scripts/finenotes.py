"""Read and annotate FineNotes notebooks from Claude Code, through the running Obsidian app.

Every change goes through FineNotes' own code (its AI tools and its "new notebook"), so the
file format is never touched by hand: the owner can undo each step, and the tablet sees it
after Syncthing. Needs Obsidian open on this PC (the Obsidian CLI talks to it).

    python .claude/scripts/finenotes.py new   <folder> <title>
    python .claude/scripts/finenotes.py pdf   <folder> <file.pdf> [<file.pdf> ...]
    python .claude/scripts/finenotes.py pages <notebook.md>
    python .claude/scripts/finenotes.py read  <notebook.md> <page> [<page> ...]
    python .claude/scripts/finenotes.py tool  <notebook.md> '<json with "tool" + its args>' | @call.json
    python .claude/scripts/finenotes.py split <notebook.md> <page> <title> <folder>

Paths are vault-relative, pages count from 1. The tools and their arguments are listed in
`.claude/skills/learn/SKILL.md`.
"""

import base64
import json
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path

PAGE_IMAGES = Path(tempfile.gettempdir()) / "finenotes"
RESULTS = PAGE_IMAGES / "results"
RESULT_TIMEOUT_SECONDS = 60

# The paper of his course notebooks: A4 portrait, squared, yellow, no cover.
NEW_NOTEBOOK_PAPER = {
    "type": "notebook", "cover": "none", "coverColor": "navy", "ruling": "squared",
    "boardRuling": "blank", "paper": "yellow", "size": "standard", "landscape": False,
}

# Run without a console, the Obsidian CLI returns empty unless the eval answers at once
# (rendering a page or awaiting a timer is already too slow). So the eval only schedules the
# work and returns 'started'; Obsidian writes the result to args.out, which we wait for.
# __BODY__ sees `args`, `fs` and `openView()` (the FineNotes view of args.path, opened in a
# background tab if needed). Single quotes only, no // comments: it travels as one argument.
EVAL_JS = """
(() => {
  const fs = require('fs');
  const args = JSON.parse(new TextDecoder().decode(Uint8Array.from(atob('__PAYLOAD__'), c => c.charCodeAt(0))));
  const findView = () => {
    let found = null;
    app.workspace.iterateAllLeaves(l => {
      if (l.view.getViewType() === 'goodobsidian-view' && l.view.file?.path === args.path) found = l.view;
    });
    return found;
  };
  const openView = async () => {
    let view = findView();
    if (view?.doc) return view;
    const file = app.vault.getFileByPath(args.path);
    if (!file) throw new Error('No notebook at ' + args.path);
    await app.workspace.getLeaf('tab').openFile(file, { active: false });
    for (let waited = 0; !(view = findView())?.doc && waited < 10000; waited += 250)
      await new Promise(r => setTimeout(r, 250));
    if (!view?.doc) throw new Error('FineNotes did not open ' + args.path);
    return view;
  };
  const work = async () => { __BODY__ };
  setTimeout(() => work()
    .catch(e => JSON.stringify({ error: String(e) }))
    .then(out => { fs.writeFileSync(args.out + '.part', out); fs.renameSync(args.out + '.part', args.out); }), 0);
  return 'started';
})()
"""


def obsidian_eval(body: str, args: dict) -> dict:
    """Run `body` (JS that returns a JSON string) inside Obsidian and return its parsed result."""
    RESULTS.mkdir(parents=True, exist_ok=True)
    result_file = RESULTS / f"{uuid.uuid4().hex}.json"
    payload = base64.b64encode(json.dumps({**args, "out": result_file.as_posix()}).encode()).decode()
    script = EVAL_JS.replace("__PAYLOAD__", payload).replace("__BODY__", body)
    code = " ".join(script.split())  # the CLI drops a multi-line argument
    started = subprocess.run(
        ["obsidian", "eval", f"code={code}"],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
    ).stdout.strip()
    if started != "=> started":
        raise RuntimeError(f"Obsidian eval failed (is Obsidian open?): {started}")
    deadline = time.monotonic() + RESULT_TIMEOUT_SECONDS
    while not result_file.exists():
        if time.monotonic() > deadline:
            raise TimeoutError(f"No answer from Obsidian after {RESULT_TIMEOUT_SECONDS} s")
        time.sleep(0.2)
    result = json.loads(result_file.read_text(encoding="utf-8"))
    result_file.unlink()
    if isinstance(result, dict) and result.get("error"):
        raise RuntimeError(result["error"])
    return result


def create_notebook(folder: str, title: str) -> str:
    """Let FineNotes create <folder>/<title>/<title>.notebook.md on his course paper.
    Returns the new notebook's path."""
    return obsidian_eval(
        "const plugin = app.plugins.plugins.finenotes;"
        "const file = await plugin.createNotebook(args.title, args.paper, args.folder, undefined, true, false);"
        "if (!file) throw new Error('FineNotes could not create the notebook (see its notice)');"
        "return JSON.stringify({ path: file.path });",
        {"folder": folder, "title": title, "paper": NEW_NOTEBOOK_PAPER},
    )["path"]


def notebook_from_pdf(pdf: str, folder: str) -> str:
    """FineNotes' own "New notebook from PDF": <folder>/<stem>/<stem>.notebook.md, the pages
    as editable PDF backgrounds that keep pointing at `pdf` where it lies. Returns the path."""
    return obsidian_eval(
        "const plugin = app.plugins.plugins.finenotes;"
        "const pdf = app.vault.getFileByPath(args.pdf);"
        "if (!pdf) throw new Error('No PDF at ' + args.pdf);"
        "const file = await plugin.createNotebookFromPdfBytes(pdf.basename, args.paper, args.folder,"
        "  () => app.vault.readBinary(pdf), pdf.path, false);"
        "if (!file) throw new Error('FineNotes could not import the PDF (see its notice)');"
        "return JSON.stringify({ path: file.path });",
        {"pdf": pdf.replace("\\", "/"), "folder": folder, "paper": NEW_NOTEBOOK_PAPER},
    )["path"]


class FineNotesBridge:
    """One notebook, driven through its FineNotes view inside the running Obsidian."""

    def __init__(self, notebook_path: str):
        self.path = notebook_path.replace("\\", "/")

    def page_count(self) -> int:
        return self._run("return JSON.stringify({ pages: view.doc.pages.length });")["pages"]

    def read_pages(self, pages: list[int]) -> list[Path]:
        """Save each page as a PNG and return the paths; FineNotes skips empty pages."""
        # Obsidian writes the PNGs itself, so megabytes of base64 never pass through the CLI.
        PAGE_IMAGES.mkdir(exist_ok=True)
        result = self._run(
            "const got = await view.collectAskPages(args.pages.map(p => p - 1));"
            "const saved = got.pageNumbers.map((n, i) => {"
            "  const target = args.stem + '-p' + n + '.png';"
            "  fs.writeFileSync(target, Buffer.from(got.images[i].base64, 'base64'));"
            "  return target; });"
            "return JSON.stringify({ saved });",
            pages=pages, stem=(PAGE_IMAGES / Path(self.path).stem).as_posix(),
        )
        return [Path(p) for p in result["saved"]]

    def run_tool(self, call: dict) -> dict:
        # FineNotes' own parser renames add_table's `rows` to `cells` before runAskTool sees it.
        if call.get("tool") == "add_table" and "rows" in call:
            call = {**call, "cells": call.pop("rows")}
        return self._run("return JSON.stringify(await view.runAskTool(args.call));", call=call)

    def split_page(self, page: int, title: str, folder: str) -> str:
        """Move one page into a new notebook <folder>/<title>/<title>.notebook.md, with
        FineNotes' own "move pages to new notebook" (undoable there). Returns the new path.
        FineNotes refuses to move a notebook's last page, so a blank page is added first."""
        return self._run(
            "const plugin = app.plugins.plugins.finenotes;"
            "const target = args.folder + '/' + args.title;"
            "if (app.vault.getAbstractFileByPath(target)) throw new Error(target + ' exists already');"
            "const surface = view.surface;"
            "const page = surface.document.pages[args.page - 1];"
            "if (!page) throw new Error('no page ' + args.page);"
            "if (surface.document.pages.length === 1)"
            "  await view.runAskTool({ tool: 'add_page', after: 1 });"
            "await view.sendPages(surface, [page], { destination: { kind: 'new', title: args.title }, copy: false });"
            "if (view.save) await view.save();"
            "const made = app.vault.getFiles()"
            "  .filter(f => f.name === args.title + '.notebook.md')"
            "  .sort((a, b) => b.stat.ctime - a.stat.ctime)[0];"
            "if (!made) throw new Error('FineNotes did not make the notebook (see its notice)');"
            "if (!app.vault.getAbstractFileByPath(args.folder)) await app.vault.createFolder(args.folder);"
            "if (made.parent.name === args.title) {"
            "  if (made.parent.path !== target) await app.fileManager.renameFile(made.parent, target);"
            "} else {"
            "  await app.vault.createFolder(target);"
            "  await app.fileManager.renameFile(made, target + '/' + made.name);"
            "}"
            "return JSON.stringify({ path: target + '/' + args.title + '.notebook.md' });",
            page=page, title=title, folder=folder,
        )["path"]

    def _run(self, body: str, **args) -> dict:
        return obsidian_eval("const view = await openView();" + body, {"path": self.path, **args})


def main(argv: list[str]) -> None:
    command, rest = argv[0], argv[1:]
    if command == "new":
        print(create_notebook(*rest))
    elif command == "pdf":
        for pdf in rest[1:]:
            print(notebook_from_pdf(pdf, rest[0]))
    elif command == "pages":
        print(FineNotesBridge(rest[0]).page_count())
    elif command == "read":
        for image in FineNotesBridge(rest[0]).read_pages([int(p) for p in rest[1:]]):
            print(image)
    elif command == "split":
        notebook, page, title, folder = rest
        print(FineNotesBridge(notebook).split_page(int(page), title, folder))
    elif command == "tool":
        # '@file.json' instead of inline JSON: text like 250'000 breaks shell quoting.
        raw = Path(rest[1][1:]).read_text(encoding="utf-8") if rest[1].startswith("@") else rest[1]
        print(json.dumps(FineNotesBridge(rest[0]).run_tool(json.loads(raw)), ensure_ascii=False))
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    main(sys.argv[1:])
