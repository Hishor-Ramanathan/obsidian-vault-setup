"""Report structural drift in the vault. Reads only - never renames or writes.

    python .claude/scripts/tidy.py              # all checks
    python .claude/scripts/tidy.py --orphans    # + inbound-link scan (slow)

Exit code 1 only for the BLOCKING checks: the ones that break a Base silently. The
git pre-commit hook (.claude/git-hooks/pre-commit) runs this, so those cannot be
committed. Everything else is drift: reported, never blocking.

Every check here corresponds to a verification the vault's CLAUDE.md already asks
for after a restructure. The point is that they run in one command instead of from
memory, and that the journal is inspected without being touched.
"""

import re
import sys
from pathlib import Path

VAULT = Path(__file__).resolve().parents[2]
JOURNAL = VAULT / "Journal"
SKIP = ("_archive", ".git", ".obsidian", ".claude", ".claudian", "Pictures",
        ".stversions", ".scratch")  # Syncthing's old versions, the local issue tracker

# Written by a plugin (FineNotes, Excalidraw), not by a person: their frontmatter is
# the plugin's business and carries no note_type.
GENERATED = (".notebook.md", ".excalidraw.md")

# A note or a view disappears and nothing errors. These fail the commit.
BLOCKING = {"frontmatter-unclosed", "frontmatter-malformed", "base-dead-path",
            "base-dead-newitemfolder", "base-newitemfolder", "base-in-ignored-folder"}

TAG_LIST = VAULT / "System/Tags.md"
NOTES = VAULT / "Notes"
NOTES_SUBFOLDERS = {"Notebook"}  # FineNotes notebooks; anything else is a topic folder

MONTHS = ("January February March April May June July August September October "
          "November December").split()

findings = []


def ignored_prefixes():
    """Folders Obsidian hides from search - and therefore from every Base.

    A Base whose folder sits under one of these renders completely empty, with
    the cause two folders away in a config file and no error anywhere. Issue #4.
    """
    import json
    config = VAULT / ".obsidian/app.json"
    if not config.exists():
        return ()
    raw = json.loads(config.read_text(encoding="utf-8")).get("userIgnoreFilters", [])
    return tuple(f.strip("/") for f in raw if not f.startswith("/"))


IGNORED = ignored_prefixes()
ALLOWED_TAGS = set()  # filled in main(), after VAULT is final (tests point it elsewhere)


POSITIVE_FOLDER = re.compile(
    r'(?P<not>!?)\s*(?:file\.)?(?:inFolder|containsAll)\(\s*"(?P<path>[^"]+)"')


def flag_ignored_targets(rel, text):
    """A Base that *selects* a hidden folder renders empty, with no error anywhere.

    Only positive filters matter. `!file.inFolder("5 Settings")` excludes a folder
    that is already hidden - redundant, not broken.
    """
    for match in POSITIVE_FOLDER.finditer(text):
        if match.group("not"):
            continue
        target = match.group("path")
        if any(target == h or target.startswith(h + "/") for h in IGNORED):
            note("base-in-ignored-folder",
                 "%s -> %s (hidden by userIgnoreFilters)" % (rel, target))


def note(check, detail):
    findings.append((check, detail))


def notes():
    """Every markdown note outside the skip list."""
    for p in VAULT.rglob("*.md"):
        rel = p.relative_to(VAULT).as_posix()
        if any(part in SKIP for part in rel.split("/")) or ".sync-conflict-" in rel:
            continue  # a Syncthing conflict copy is not a note
        yield p, rel


def check_journal_names():
    """Month and week folders must be zero-padded, English, and `<N> Week`.

    Unpadded numbers sort as text, so `10 October` lands before `9 September` and
    `3 Week` after `28 Week`. The pattern matters beyond looks: the daily template
    dispatches on /^\\d{1,2}\\s+Week$/i, so a folder named `Week 10` gets no weekly
    template at all and the weekly review silently never generates.
    """
    for year in sorted(p for p in JOURNAL.glob("[0-9][0-9][0-9][0-9]") if p.is_dir()):
        for month in sorted(p for p in year.iterdir() if p.is_dir()):
            m = re.match(r"^(\d{1,2}) (\S+)$", month.name)
            if not m:
                note("journal-month", "unrecognised: %s" % month.name)
                continue
            num, name = m.groups()
            if len(num) == 1:
                note("journal-pad", "%s -> %s" % (month.name, "0" + month.name))
            if name not in MONTHS:
                note("journal-lang", "%s is not English (locale drift)" % month.name)

            for week in sorted(p for p in month.iterdir() if p.is_dir()):
                if re.match(r"^Week (\d{1,2})$", week.name):
                    n = week.name.split()[1]
                    note("journal-week-pattern",
                         "%s/%s -> %s Week  (no weekly template applied)"
                         % (month.name, week.name, n.zfill(2)))
                elif re.match(r"^(\d{1,2}) Week$", week.name):
                    n = week.name.split()[0]
                    if len(n) == 1:
                        note("journal-pad", "%s/%s -> 0%s" % (month.name, week.name, week.name))
                else:
                    note("journal-week-pattern", "unrecognised: %s" % week.name)


def check_folder_notes():
    """A folder note is `<folder>/<folder>.md`. Missing or empty means a dead hub.

    Only folders that *claim* to be a section are checked, because most folders are
    not meant to have one: a folder holding a `.base` is a hub by construction, and
    a journal month or week folder is one the daily template is supposed to create.
    Checking every folder instead produced forty findings about template
    directories and attachment leaves, which is how a report teaches you to ignore
    it.
    """
    candidates = {p.parent for p in VAULT.rglob("*.base")}
    candidates |= {p for p in JOURNAL.rglob("*") if p.is_dir()}

    for folder in sorted(candidates):
        rel = folder.relative_to(VAULT).as_posix()
        if any(part in SKIP for part in rel.split("/")) or rel.startswith("System"):
            continue
        fn = folder / (folder.name + ".md")
        if not fn.exists():
            note("folder-note-missing", rel)
        elif fn.stat().st_size < 20:
            note("folder-note-empty", "%s (%d bytes)" % (rel, fn.stat().st_size))


def check_frontmatter():
    """Frontmatter must parse, and non-journal notes should carry note_type.

    A block whose closing `---` was eaten stops being frontmatter at all, and the
    note then vanishes from every Base that filters on a property. That has
    happened here before, via a `perl -pe` pattern ending in `\\s*$`.
    """
    for p, rel in notes():
        # Templates are config, not notes: their frontmatter is
        # generated by Templater at insertion.
        # CLAUDE.md is an instruction file that happens to end in .md.
        if rel.startswith("System/Templates/") or rel == "CLAUDE.md":
            continue
        is_journal = rel.startswith("Journal/")
        text = p.read_text(encoding="utf-8", errors="replace")
        if not text.startswith("---"):
            if not is_journal:
                note("no-frontmatter", rel)
            continue
        end = text.find("\n---", 3)
        if end == -1:
            note("frontmatter-unclosed", rel)
            continue
        block = text[3:end].strip("\n")
        for line in block.splitlines():
            if line.strip() and not re.match(r"^\s*(- |[A-Za-z_][\w -]*:)", line):
                note("frontmatter-malformed", "%s: %r" % (rel, line[:60]))
        if rel.endswith(GENERATED) or "excalidraw-plugin:" in block:
            continue
        if "note_type:" not in block and not is_journal:
            note("no-note-type", rel)
        check_properties(rel, block)


def allowed_tags():
    """The first column of the table in System/Tags.md."""
    if not TAG_LIST.exists():
        return set()
    return set(re.findall(r"^\| `([^`]+)`", TAG_LIST.read_text(encoding="utf-8"), re.M))


def check_properties(rel, block):
    """The property rules that used to be prose in .claude/rules/note-conventions.md.

    `created` is stored ISO: `01.08.2026` makes it a Text property, which cannot
    sort, filter by range or use the date picker. `modified` is always just the
    creation date (Templater fills it once); `file.mtime` is the real one. Tags
    come from System/Tags.md only, so the list stays a controlled vocabulary. `repo:`
is checked by check_repo.
    """
    created = re.search(r"^created:[ \t]*(.*)$", block, re.M)
    if created and not re.match(r"[\"']?\d{4}-\d{2}-\d{2}", created.group(1)):
        note("created-not-iso", "%s: %s" % (rel, created.group(1).strip()))
    if re.search(r"^modified:", block, re.M):
        note("modified-field", rel)
    repo = re.search(r"^repo:[ \t]*[\"']?([^\"'\n]+)", block, re.M)
    if repo:
        check_repo(rel, Path(repo.group(1).strip()))
    tags = re.search(r"^tags:(.*(?:\n[ \t]+- .*)*)", block, re.M)
    if tags:
        for tag in re.findall(r"[\w/-]+", tags.group(1).replace("- ", " ")):
            if tag not in ALLOWED_TAGS:
                note("unknown-tag", "%s: %s" % (rel, tag))


def check_repo(rel, repo):
    """A project note's `repo:` is how Claude gets from the vault to the code.

    The folder must exist and hold a CLAUDE.md, or a session started there knows
    nothing about the project. Not blocking: the repo may live on another machine.
    """
    if not repo.is_dir():
        note("repo-missing", "%s -> %s" % (rel, repo))
    elif not (repo / "CLAUDE.md").is_file():
        note("repo-no-claude-md", "%s -> %s" % (rel, repo))


def check_task_checkboxes():
    """Every task lives in Google Tasks; an open `- [ ]` in a note is a second truth.

    The journal is left alone: its old daily notes predate the rule (2026-11-03) and
    are history. System/ holds the templates and Claude's own backlog.
    """
    for p, rel in notes():
        if rel.startswith(("Journal/", "System/")) or rel.endswith(GENERATED):
            continue
        if re.search(r"^\s*- \[ \] ", p.read_text(encoding="utf-8", errors="replace"), re.M):
            note("task-checkbox", rel)


def check_notes_is_flat():
    """Notes/ has no topic folders: the kind is note_type, the topic is a tag."""
    if not NOTES.is_dir():
        return
    for folder in sorted(p for p in NOTES.iterdir() if p.is_dir()):
        if folder.name not in NOTES_SUBFOLDERS:
            note("notes-topic-folder", folder.relative_to(VAULT).as_posix())


def check_bases():
    """Every path a base names must exist: newItemFolder and any inFolder()."""
    for b in VAULT.rglob("*.base"):
        rel = b.relative_to(VAULT).as_posix()
        if rel.startswith("_archive"):
            continue
        text = b.read_text(encoding="utf-8", errors="replace")
        flag_ignored_targets(rel, text)
        for m in re.finditer(r'newItemFolder:\s*"?([^"\n]+)"?', text):
            folder = m.group(1).strip()
            if not (VAULT / folder).is_dir():
                note("base-dead-newitemfolder", "%s -> %s" % (rel, folder))
            elif folder != "Notes":
                note("base-newitemfolder", "%s -> %s (always Notes)" % (rel, folder))
        for m in re.finditer(r'(?:inFolder|containsAll)\(\s*"([^"]+)"', text):
            if not (VAULT / m.group(1)).is_dir():
                note("base-dead-path", "%s -> %s" % (rel, m.group(1)))


def check_orphans():
    """Notes nothing links to. Slow: one pass per note.

    ponytail: O(notes x notes) substring scan. Fine at this vault's size (~500
    notes, a couple of seconds). If it ever drags, build one link index instead.
    """
    all_notes = list(notes())
    corpus = "\n".join(p.read_text(encoding="utf-8", errors="replace") for p, _ in all_notes)
    for p, rel in all_notes:
        if p.stem == "Home" or rel.startswith("System"):
            continue
        if ("[[%s" % p.stem) not in corpus:
            note("orphan", rel)


def run_checks(orphans=False):
    global ALLOWED_TAGS
    ALLOWED_TAGS = allowed_tags()
    check_journal_names()
    check_folder_notes()
    check_frontmatter()
    check_task_checkboxes()
    check_notes_is_flat()
    check_bases()
    if orphans:
        check_orphans()


def main():
    run_checks(orphans="--orphans" in sys.argv)

    if not findings:
        print("No drift found.")
        return 0

    width = max(len(c) for c, _ in findings)
    last = None
    for check, detail in findings:
        if check != last:
            print()
            last = check
        print("%-*s  %s" % (width, check, detail))
    blocking = sum(1 for check, _ in findings if check in BLOCKING)
    print("\n%d findings across %d checks, %d blocking"
          % (len(findings), len(set(c for c, _ in findings)), blocking))
    return 1 if blocking else 0


if __name__ == "__main__":
    sys.exit(main())
