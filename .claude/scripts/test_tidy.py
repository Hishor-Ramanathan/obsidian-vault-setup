"""Each tidy check, against a throwaway vault.

    python -m pytest .claude/scripts/test_tidy.py -q
"""

import pytest

import tidy


@pytest.fixture
def vault(tmp_path, monkeypatch):
    """An empty vault that tidy looks at instead of the real one."""
    monkeypatch.setattr(tidy, "VAULT", tmp_path)
    monkeypatch.setattr(tidy, "JOURNAL", tmp_path / "Journal")
    monkeypatch.setattr(tidy, "NOTES", tmp_path / "Notes")
    monkeypatch.setattr(tidy, "TAG_LIST", tmp_path / "System/Tags.md")
    monkeypatch.setattr(tidy, "findings", [])
    for folder in ("Journal", "Notes", "System"):
        (tmp_path / folder).mkdir()
    (tmp_path / "System/Tags.md").write_text(
        "---\nnote_type: System\n---\n| `topic/ai` | AI | 1 |\n", encoding="utf-8")
    return tmp_path


def write(vault, rel, text):
    path = vault / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def found(vault):
    tidy.run_checks()
    return {check for check, _ in tidy.findings}


CLEAN_NOTE = "---\nnote_type: Permanent Note\ncreated: 2026-08-01\ntags:\n  - topic/ai\n---\nText\n"


def test_clean_note_has_no_findings(vault):
    write(vault, "Notes/Deep Work.md", CLEAN_NOTE)
    assert found(vault) == set()


def test_european_created_date_is_flagged(vault):
    write(vault, "Notes/A.md", "---\nnote_type: X\ncreated: 01.08.2026 16:00\n---\n")
    assert found(vault) == {"created-not-iso"}


def test_modified_field_is_flagged(vault):
    write(vault, "Notes/A.md", "---\nnote_type: X\nmodified: 2026-08-01\n---\n")
    assert found(vault) == {"modified-field"}


def test_tag_outside_the_tag_list_is_flagged(vault):
    write(vault, "Notes/A.md", "---\nnote_type: X\ntags:\n  - topic/ai\n  - datasets\n---\n")
    tidy.run_checks()
    assert tidy.findings == [("unknown-tag", "Notes/A.md: datasets")]


def project_note(repo):
    return "---\nnote_type: Hub\nrepo: %s\n---\n" % repo.as_posix()


def test_repo_that_does_not_exist_is_flagged(vault):
    write(vault, "Notes/P.md", project_note(vault / "gone"))
    assert found(vault) == {"repo-missing"}


def test_repo_without_claude_md_is_flagged(vault):
    (vault / "code").mkdir()
    write(vault, "Notes/P.md", project_note(vault / "code"))
    assert found(vault) == {"repo-no-claude-md"}


def test_repo_with_claude_md_is_clean(vault, tmp_path_factory):
    repo = tmp_path_factory.mktemp("code")  # outside the vault, like a real repo
    (repo / "CLAUDE.md").write_text("what this is", encoding="utf-8")
    write(vault, "Notes/P.md", project_note(repo))
    assert found(vault) == set()


def test_open_checkbox_is_flagged_outside_the_journal(vault):
    write(vault, "Notes/A.md", "---\nnote_type: X\n---\n- [ ] call the bank\n")
    write(vault, "Journal/2026/08 August/32 Week/01.08.2026.md", "- [ ] old habit\n")
    tidy.check_task_checkboxes()
    assert tidy.findings == [("task-checkbox", "Notes/A.md")]


def test_topic_folder_in_notes_is_flagged_but_notebook_is_not(vault):
    (vault / "Notes/Notebook").mkdir()
    (vault / "Notes/Psychology").mkdir()
    tidy.check_notes_is_flat()
    assert tidy.findings == [("notes-topic-folder", "Notes/Psychology")]


def test_generated_notebook_needs_no_note_type(vault):
    write(vault, "Reading/Seneca/Seneca.notebook.md", "---\nmodified: 2026-11-05\n---\n")
    assert found(vault) == set()


def test_old_syncthing_versions_are_not_scanned(vault):
    write(vault, ".stversions/Notes/A~20261125.md", "no frontmatter at all")
    assert found(vault) == set()


def test_unclosed_frontmatter_blocks_the_commit(vault):
    write(vault, "Notes/A.md", "---\nnote_type: X\nstatus: Archived---\nText\n")
    assert tidy.main() == 1


def test_base_must_create_new_items_in_notes(vault):
    (vault / "Essentials").mkdir()
    write(vault, "Essentials/Essentials.md", CLEAN_NOTE)
    write(vault, "Essentials/Library.base", "newItemFolder: Essentials\n")
    assert found(vault) == {"base-newitemfolder"}
    assert tidy.main() == 1


def test_drift_alone_does_not_block(vault):
    write(vault, "Notes/A.md", "---\ncreated: 2026-08-01\n---\n")
    assert tidy.main() == 0  # no-note-type is reported, but it is not blocking
