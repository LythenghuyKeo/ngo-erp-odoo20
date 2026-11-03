# Repository guidance for coding agents

Read [README.md](README.md) and [architecture.md](architecture.md) before changing
the application. Preserve unrelated local work and keep each task within scope.

## Test file names

- Name Python test files `test_<subject>.py`, using lowercase snake_case.
- For Odoo addons, place them in `addons/<addon>/tests/`. Examples include
  `test_grant.py`, `test_allocation.py`, and `test_funding_permissions.py`.
- Use `test_<entity>_factory.py` only when the file specifically tests that
  entity's factory. The factory suffix is not required for other test files.
- Import each Odoo test module in the addon's `tests/__init__.py`. File naming
  alone does not register the module with Odoo's test runner.

## Test function and method names

- Use descriptive names in the form `test_<what>_<when>_<expected>`.
- Example: `test_allocation_when_grant_limit_exceeded_rejects_approval`.
- `_then_` is optional wording, not an additional required naming segment.
- File naming and function naming are separate rules. A function naming rule
  does not prescribe a test filename, and a test directory setting does not
  prescribe either naming convention.

## Applying these conventions

- This file explicitly establishes the filename convention. Do not describe
  an incidental pattern shared by earlier PRs as a pre-existing requirement.
- Apply the conventions to new tests and tests substantially changed by the
  current task. Do not rename unrelated existing tests solely for consistency.
- Add or update meaningful tests alongside implementation changes. Cover pure
  domain rules with unit tests and Odoo persistence, workflows, permissions,
  and external endpoints with integration tests as applicable to the change.
- Keep tests in this repository's existing architecture and framework; do not
  create unrelated layer directories merely to match another project's guide.
- Run `make quality` and the relevant documented Docker/Odoo tests when changing
  application behavior. Use disposable test databases, preserve development data,
  and report checks that could not run accurately.
- Naming compliance does not establish test coverage. Cite an actual coverage
  policy and measurement before claiming a numeric coverage target was met.
