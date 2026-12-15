# Project Gantt Resource Leveling (linkdot_project_leveling)

Remove the overloads of the assignees of a project by moving tasks later, from the Project Gantt
chart on **Odoo 20 Community**. No Enterprise code, no CDN, no core change. Builds on
`linkdot_project_resource` (load and working time) and `linkdot_project_dependency` (links and
critical path).

## Features

- Button **Level...** in the title bar of the resource load panel (chart of one project) opens the
  proposal: start date (tasks starting before it do not move; default today) and, optionally, only
  some people.
- **Compute the Proposal** lists the tasks that move (old and new dates, working days moved,
  reason: overload or predecessor moved), the overloaded person-days before → after and the
  project finish before → after. **Apply** writes it; nothing is written before.
- Rules:
  - the load of every project counts, with the working time and time off of each person
    (same computation as the resource panel);
  - durations and task dependencies (all link types and lags) are kept; tasks only move later;
  - tasks are placed in the order of their links; among the tasks ready, the earlier planned
    start first, then critical tasks, smaller float, starred tasks, WBS order: critical tasks keep
    their place, the others move;
  - only open leaf tasks the user can modify move; summary tasks follow their sub-tasks; tasks of
    other projects never move;
  - a task needing more hours a day than a person's working time only waits for a day without
    other work; when no free period is found within a year (260 working days) the task stays and is
    reported as still overloaded.
- **Apply** computes the proposal again: if the tasks changed meanwhile, the new proposal is shown
  instead of being written. The successors that are not leveled follow (dependency push).

## Technical notes

- `services/leveling.py`: serial schedule generation (pure functions, tested without the ORM).
- `models/project_task.py`: `_linkdot_leveling_plan(project, level_from, user_ids)` and
  `_linkdot_leveling_apply(project, level_from, user_ids, fingerprint)`. The load of the tasks that
  do not move comes from `linkdot_resource_load`. Links to or from summary tasks are applied to
  their leaves (a summary predecessor uses the roll-up of its leaves).
- At most 2000 tasks per project.

## Tests

```
odoo -d <test db> -i linkdot_project_leveling --test-tags /linkdot_project_leveling --stop-after-init
```

12 tests: overlaps, no move without overload, order and fixed tasks, links (also from a summary
task), time off and oversized tasks, unresolved overloads, overloaded-day count, plan and apply,
stale proposal and scope (start date, done tasks), load of other projects and selected people,
rights, the wizard.
