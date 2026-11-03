# Move the architecture document into docs

## Changes

- Moved the root architecture document to `docs/architecture.md` without changing
  its contents.
- Updated `README.md`, `AGENTS.md` and `docs/README.md` to reference the new path
  and reflect it in the repository layouts.
- Updated `scripts/check_docs.py` so the former root document is no longer listed
  as a root-level documentation file. Its new path is already recognized by the
  checker's existing documentation-directory handling.

## Verification and scope

The moved file's SHA-256 matches the original. Relative Markdown links, `make devlog`,
`make quality`, `make docs-check` and `git diff --check` passed. The final reviewer
reported no actionable findings.
This change does not alter addon behavior or the architecture proposal itself;
Docker/Odoo application tests are not needed for the document relocation.
