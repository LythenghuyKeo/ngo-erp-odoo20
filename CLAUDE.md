# Claude Code Project Instructions — NGO ERP on Odoo 20

@AGENTS.md

[AGENTS.md](AGENTS.md), imported above, holds the rules for every agent. Do not repeat them
here. Edit AGENTS.md so all agents stay in sync. This file only adds Claude Code specifics.

## Agent types for orchestration

There is no `.claude/agents/` catalog in this repository. Use the built-in agent types in the
`Agents Assign` table:

| Subagent type | AGENTS.md role | Use for |
|---|---|---|
| `Explore` | Explorer | Finding models, external IDs, inherited views, Odoo core examples |
| `Plan` | Planner | Model design, migration/upgrade strategy, security role design |
| `general-purpose` | Implementer / Security reviewer | Multi-step implementation, security review pass |
| *(orchestrator itself)* | Implementer | Small or single-addon work |

## Final review

Run the mandatory final review once, with the project `odoo-code-review` skill
([.claude/skills/odoo-code-review/SKILL.md](.claude/skills/odoo-code-review/SKILL.md), OCA-style
checklist plus `python3 scripts/review_precheck.py`), the `/code-review` skill or a single
`general-purpose` reviewer agent over every changed file (code and docs), then fix its findings:

```markdown
## Agents Assign (Final Review)
| Agent | Type | Task |
|-------|------|------|
| code-reviewer | general-purpose (or /code-review) | Review and fix all changed files, including docs |
```

Use the `/security-review` skill for the dedicated security pass on role, ACL, `sudo()`,
controller or raw-SQL changes.

## Claude-specific reminders

- Before reporting done, run `make quality`.
- Report checks that could not run (for example, `make test` without a local `.env`) as not run,
  with the reason.
