"""Habit consistency, read straight from the daily notes. Read-only.

    python .claude/scripts/habits.py             # last 30 days, worst first
    python .claude/scripts/habits.py --days 14
    python .claude/scripts/habits.py --json
    python .claude/scripts/habits.py --selftest

Daily notes carry no reliable `created:` frontmatter (17 of 143 have one), and
adding it is forbidden by CLAUDE.md, so the DD.MM.YYYY filename is the date.

Two formats, OR'd per day: legacy `- [x] Meditate` task lines, and since
2026-10-27 frontmatter booleans (`meditate: true`) that the cockpit writes
(true = kept, false = offered but not kept).

Which habits exist comes from the habit notes in Essentials/Habits/
(`note_type: Habit`, spec System/Specs/2026-10-27 Habits board.md): `property`
is the frontmatter key, `aliases` are old names legacy lines still use (Gym).

A day the habit never appeared on is neither kept nor broken - it is skipped.
From a habit's `tracked_since` on, a daily note without its property is a miss
instead, otherwise a habit no template mentions could never be missed.
"""

import json
import re
import sys
import tempfile
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path
from typing import NamedTuple

VAULT = Path(__file__).resolve().parents[2]
JOURNAL = VAULT / "Journal"
HABITS = VAULT / "Essentials" / "Habits"
DAILY_NAME = re.compile(r"^(\d{2})\.(\d{2})\.(\d{4})$")
CHECKBOX = re.compile(
    r"^[ \t]*- \[(?P<mark>.)\][ \t]+(?P<name>[^\s][^\r\n]*?)[ \t]*$", re.M)
# `[ \t]`, never `\s`: `\s` crosses the newline after an empty `- [ ] ` and
# swallows the whole next line as a habit name.
MIN_APPEARANCES = 3  # below this it is a one-off to-do, not a habit

FRONTMATTER = re.compile(r"\A---\r?\n(?P<body>.*?)^---[ \t]*\r?$", re.S | re.M)
KEY_VALUE = re.compile(r"^(?P<key>[\w-]+):[ \t]*(?P<value>.*?)[ \t]*$")
LIST_ITEM = re.compile(r"^[ \t]+-[ \t]+(?P<item>.+?)[ \t]*$")


class Habit(NamedTuple):
    name: str
    property: str
    tracked_since: date | None
    aliases: tuple


def frontmatter_of(text):
    """Flat `key: value` and `key:` + `  - item` lists; enough for daily and habit notes."""
    match = FRONTMATTER.match(text)
    fields, key = {}, None
    for line in match.group("body").splitlines() if match else []:
        item = LIST_ITEM.match(line)
        if item and isinstance(fields.get(key), list):
            fields[key].append(item.group("item").strip("\"'"))
            continue
        pair = KEY_VALUE.match(line)
        if pair:
            key, value = pair.groups()
            fields[key] = value.strip("\"'") if value else []
    return fields


def read_habits(folder=HABITS):
    """Every habit note, archived ones too: their history still counts."""
    habits = []
    for path in sorted(folder.glob("*.md")):
        fields = frontmatter_of(path.read_text(encoding="utf-8", errors="replace"))
        if fields.get("note_type") != "Habit" or not fields.get("property"):
            continue
        since = fields.get("tracked_since")
        habits.append(Habit(path.stem, fields["property"],
                            date.fromisoformat(since[:10]) if since else None,
                            tuple(fields.get("aliases") or ())))
    return habits


def read_ledger(journal=JOURNAL, habits=None):
    """date -> {habit: kept}, over every daily note in the journal."""
    habits = read_habits() if habits is None else habits
    ledger = defaultdict(dict)
    for path in journal.rglob("*.md"):
        stamp = DAILY_NAME.match(path.stem)
        if not stamp:
            continue
        day, month, year = (int(part) for part in stamp.groups())
        text = path.read_text(encoding="utf-8", errors="replace")
        entry = ledger[date(year, month, day)]
        for name, kept in marks_in(text, habits):
            entry[name] = entry.get(name, False) or kept
        for habit in habits:
            if habit.tracked_since and date(year, month, day) >= habit.tracked_since:
                entry.setdefault(habit.name, False)
    return ledger


def marks_in(text, habits):
    """(habit, kept) for every habit's frontmatter boolean and every checkbox in one note."""
    fields = frontmatter_of(text)
    for habit in habits:
        value = fields.get(habit.property)
        # Only a literal true/false counts; an empty value means the note never offered it.
        if isinstance(value, str) and value.lower() in ("true", "false"):
            yield habit.name, value.lower() == "true"
    # Renamed habits keep their history: old lines still say "Gym", folded on read.
    aliases = {alias: habit.name for habit in habits for alias in habit.aliases}
    for box in CHECKBOX.finditer(text):
        yield aliases.get(box.group("name"), box.group("name")), box.group("mark").lower() == "x"


def score(ledger, window, today=None):
    """Per habit: appearances, kept, current streak, best run - worst first."""
    today = today or date.today()
    days = [today - timedelta(days=n) for n in reversed(range(window))]

    stats = {}
    for habit in {h for day in days for h in ledger.get(day, {})}:
        marks = [(day, ledger[day][habit]) for day in days if habit in ledger.get(day, {})]
        if len(marks) < MIN_APPEARANCES:
            continue

        streak, live, best, run = 0, True, 0, 0
        for _, kept in reversed(marks):
            if kept and live:
                streak += 1
            elif not kept:
                live = False
        for _, kept in marks:
            run = run + 1 if kept else 0
            best = max(best, run)

        stats[habit] = {
            "offered": len(marks),
            "kept": sum(kept for _, kept in marks),
            "streak": streak,
            "best": best,
            "last_kept": max((d.isoformat() for d, k in marks if k), default=None),
        }

    return dict(sorted(stats.items(), key=lambda kv: kv[1]["kept"] / kv[1]["offered"]))


def selftest():
    ledger = {
        date(2026, 9, 10): {"Meditate": False, "Physical Activity": True},
        date(2026, 9, 11): {"Meditate": False, "Physical Activity": True},
        date(2026, 9, 12): {"Meditate": False, "Physical Activity": True},
    }
    stats = score(ledger, window=7, today=date(2026, 9, 12))
    assert list(stats) == ["Meditate", "Physical Activity"], "worst habit must sort first"
    assert stats["Meditate"] == {"offered": 3, "kept": 0, "streak": 0, "best": 0,
                                 "last_kept": None}
    assert stats["Physical Activity"]["streak"] == 3
    assert stats["Physical Activity"]["best"] == 3
    assert score(ledger, window=7, today=date(2026, 9, 12)).get("Skipped") is None
    selftest_frontmatter()
    print("selftest ok")


def selftest_frontmatter():
    notes = {
        # property true, task line unticked: OR'd, so kept
        "26.10.2026": "---\nnote_type: Daily\nmeditate: true\nphysical_activity: false\n---\n\n- [ ] Meditate\n",
        # property false, legacy task line ticked: kept
        "27.10.2026": "---\r\nmeditate: false\r\nphysical_activity: false\r\n---\r\n- [x] Gym\r\n",
        # empty property: never offered
        "28.10.2026": "---\nmeditate:\n---\n",
        # a property name in the body is not frontmatter
        "29.10.2026": "---\nnote_type: Daily\n---\nmeditate: true\n",
    }
    habit_notes = {
        "Meditate": "---\nnote_type: Habit\nicon: \"🧘\"\nproperty: meditate\nper_week: 7\n---\n",
        # tracked from the 29th: from then on a note without the property is a miss
        "Physical Activity": "---\r\nnote_type: Habit\r\nproperty: physical_activity\r\n"
                             "tracked_since: 2026-10-29\r\naliases:\r\n  - Gym\r\n---\r\n",
        "Not a habit": "---\nnote_type: Permanent Note\nproperty: x\n---\n",
    }
    with tempfile.TemporaryDirectory() as folder:
        journal, habit_folder = Path(folder) / "Journal", Path(folder) / "Habits"
        journal.mkdir()
        habit_folder.mkdir()
        for name, text in notes.items():
            (journal / (name + ".md")).write_bytes(text.encode("utf-8"))
        for name, text in habit_notes.items():
            (habit_folder / (name + ".md")).write_bytes(text.encode("utf-8"))
        habits = read_habits(habit_folder)
        ledger = read_ledger(journal, habits)
    assert habits == [Habit("Meditate", "meditate", None, ()),
                      Habit("Physical Activity", "physical_activity", date(2026, 10, 29), ("Gym",))]
    assert ledger[date(2026, 10, 26)] == {"Meditate": True, "Physical Activity": False}
    assert ledger[date(2026, 10, 27)] == {"Meditate": False, "Physical Activity": True}
    assert ledger.get(date(2026, 10, 28), {}) == {}
    assert ledger[date(2026, 10, 29)] == {"Physical Activity": False}


def main():
    if "--selftest" in sys.argv:
        return selftest()

    window = 30
    if "--days" in sys.argv:
        window = int(sys.argv[sys.argv.index("--days") + 1])

    stats = score(read_ledger(), window)
    if "--json" in sys.argv:
        print(json.dumps({"window_days": window, "habits": stats}, indent=2))
        return

    print("Last %d days, worst first:\n" % window)
    for habit, s in stats.items():
        print("  %-34s %3d%%  %2d/%-2d  streak %-2d  best %-2d  last %s"
              % (habit, round(100 * s["kept"] / s["offered"]), s["kept"], s["offered"],
                 s["streak"], s["best"], s["last_kept"] or "never"))
    if not stats:
        print("  no habit appeared %d+ times in the window." % MIN_APPEARANCES)


if __name__ == "__main__":
    main()
