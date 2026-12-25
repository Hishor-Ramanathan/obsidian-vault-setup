"""Commit everything in the vault and push it to the server `one`. Runs daily.

    python .claude/scripts/daily_backup.py

Scheduled as the Windows task "Vault daily backup" (2026-11-11). The laptop is
the only machine that commits: Syncthing brings the server's edits here, and
this script records them. The server keeps a bare copy (one:Obsidian/Hishors_Vault.git),
so history survives if either machine dies.
"""

import subprocess
import sys
import time
from datetime import date
from pathlib import Path

VAULT = Path(__file__).resolve().parents[2]
REMOTE = "one"
STALE_LOCK_SECONDS = 3600  # a real git command holds index.lock for seconds, not an hour


def git(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], cwd=VAULT, capture_output=True, text=True)


def clear_stale_lock() -> None:
    """A crashed git left index.lock behind on 08.11 and blocked commits for 3 days."""
    git_dir = Path(git("rev-parse", "--absolute-git-dir").stdout.strip())
    lock = git_dir / "index.lock"
    if lock.exists() and time.time() - lock.stat().st_mtime > STALE_LOCK_SECONDS:
        lock.unlink()
        print(f"removed stale {lock}")


def main() -> int:
    clear_stale_lock()
    git("add", "-A")
    if git("diff", "--cached", "--quiet").returncode != 0:
        # --no-verify: the pre-commit hook guards deliberate commits. A backup must
        # never be refused, least of all when the vault is in a broken state.
        commit = git("commit", "-q", "--no-verify", "-m", f"Daily backup {date.today():%d.%m.%Y}")
        if commit.returncode != 0:
            print(commit.stderr, file=sys.stderr)
            return 1
    push = git("push", "-q", REMOTE, "--all")
    if push.returncode != 0:
        print(push.stderr, file=sys.stderr)  # server off or offline: next run catches up
        return 1
    print("backed up and pushed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
