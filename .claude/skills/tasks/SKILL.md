---
name: tasks
description: Read and change the owner's Google Tasks and read his Google Calendar. Use when the user mentions tasks, todos, Google Tasks, what is due, his calendar or schedule, or invokes /tasks.
---

# Tasks

Google Tasks is his store of record for tasks; Google Calendar for events. Nothing is
mirrored into the vault, so always ask Google, never a note.

## Tools

Tasks, through the vault MCP (spec `System/Specs/2026-10-31 Google Tasks everywhere.md`):

- `mcp__claude_ai_Hishor_Vault__list_tasks(list="", include_completed=False)`: every list
  (or one) with its tasks. Start here: it gives the task ids the other tools need.
- `mcp__claude_ai_Hishor_Vault__add_task(list, title, notes="", due="", parent_id="")`
- `mcp__claude_ai_Hishor_Vault__update_task(list, task_id, title=None, notes=None, due=None)`:
  only the fields passed change; `due=""` clears the date.
- `mcp__claude_ai_Hishor_Vault__complete_task(list, task_id, done=True)`: `done=False` unticks.
- `mcp__claude_ai_Hishor_Vault__move_task(list, task_id, to_list="", parent_id="", after_id="")`:
  to another list (subtasks come along), under a parent, after a sibling; none = top.
- `mcp__claude_ai_Hishor_Vault__set_triage(list, task_id, state)`: `""` clears.
- `mcp__claude_ai_Hishor_Vault__delete_task(list, task_id)`: only with his approval (below).
- `mcp__claude_ai_Hishor_Vault__project_tasks(note)`: a project note's tasks from its
  `tasks:` property, in order, `next` marked.

Lists are named by title, case-insensitive (`Personal`, `Studies`, `ExampleProject`…), or by id; a
wrong title returns the valid ones. `due` is a date, `YYYY-MM-DD`: Google keeps no time.

Calendar: the Google Calendar connector, `mcp__claude_ai_Google_Calendar__*`
(`list_events`, `search_events`, `create_event`…).

## Rules

- **Ask before ticking or editing a task he did not mention in this conversation.**
- **A project is a parent task in an area's list** (`Learning / BWL`), its steps the
  subtasks. A big project is a whole list (`Builder`), its sprints parent tasks with `due` =
  sprint end. The note's `tasks:` property names it. Order is focus: the top open task is next.
- **Delete only after he approved deleting that specific task in this conversation.**
- **Triage state** = the first notes line, exactly `ready-for-agent`, `ready-for-human` or
  `needs-info`; none = untriaged. `list_tasks` returns it as `triage`. Raw captures go to
  the list `Triage`. Spec `System/Specs/2026-11-03 One task truth.md`.
- "Google access expired" means the login in Cockpit lapsed: tell him to reconnect Google
  in Cockpit settings on the PC. Do not try to fix it yourself.
- What is due: overdue and today first, then the next 7 days. Never dump every list at
  him; a wall of tasks demotivates (Cockpit spec).
