# Claude Code Project Instructions — NGO ERP on Odoo 20

@AGENTS.md

[AGENTS.md](AGENTS.md), imported above, is the single source of truth for every agent: the
orchestration protocol, architecture, Odoo 20 rules, security rules, quality gates, test naming,
documentation system, Git/PR rules and definition of done. Do not restate those rules here; edit
AGENTS.md so all agents stay in sync. This file adds only what is specific to Claude Code.

## Agent types for orchestration

There is no `.claude/agents/` catalog in this repository. Use the built-in agent types in the
`Agents Assign` table:

| Subagent type | AGENTS.md role | Use for |
|---|---|---|
| `Explore` | Explorer | Finding models, external IDs, inherited views, Odoo core examples |
| `Plan` | Planner | Model design, migration/upgrade strategy, security role design |
| `general-purpose` | Implementer / Security reviewer | Multi-step implementation, security review pass |
| *(orchestrator itself)* | Implementer | Work under the cost threshold in AGENTS.md |

## Final review

Run the mandatory final review once, with the `/code-review` skill or a single `general-purpose`
reviewer agent over every changed file (code and docs), then fix its findings:

```markdown
## Agents Assign (Final Review)
| Agent | Type | Task |
|-------|------|------|
| code-reviewer | general-purpose (or /code-review) | Review and fix all changed files, including docs |
```

Use the `/security-review` skill for the dedicated security pass on role, ACL, `sudo()`,
controller or raw-SQL changes.

## Claude-specific reminders

- Before reporting done, run `make devlog`, fill the narrative from the generated block and the
  real command output, and run `make quality`.
- Report checks that could not run (for example, `make test` without a local `.env`) as not run,
  with the reason.
