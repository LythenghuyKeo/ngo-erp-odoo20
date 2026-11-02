# AI-assisted development workflow

Use this guide when asking Claude, Codex, or another coding agent to implement a task in this repository. It documents the grant access-control change as a concrete example and provides a reusable prompt for future work.

## Grant access-control flow

This is the implemented request path for `ngo.grant`. Odoo checks model access on ORM operations. Grant Managers imply Grant Viewer, so managers inherit read permission as well as their additional create and write permissions. Status-changing methods separately check the manager group on the server.

```mermaid
flowchart TD
    U[User opens or changes a grant] --> R{Assigned security group?}
    R -->|No grant group| X[Access denied: no model access]
    R -->|Grant Viewer| V[Read allowed]
    V --> C{Requested operation}
    C -->|Read| OK[Grant record returned]
    C -->|Create or write| D[Access denied by model ACL]
    C -->|Activate or close| M[Server method checks Manager group]
    R -->|Grant Manager, implies Viewer| A[Read, create, and write allowed]
    A --> C
    M -->|Not a manager| E[UserError: status change denied]
    M -->|Manager| S[Existing state transition and validation run]
    S --> OK
```

The user interface hides activation and closure buttons from viewers, but that is only a usability aid. The server-side check in `models/grant.py` is the authorization boundary and also protects calls made outside the form.

## Example implementation

### Groups: `addons/ngo_grants/security/grant_security.xml`

```xml
<record id="group_grant_viewer" model="res.groups">
    <field name="name">Grant Viewer</field>
    <field name="implied_ids" eval="[(4, ref('base.group_user'))]"/>
</record>
<record id="group_grant_manager" model="res.groups">
    <field name="name">Grant Manager</field>
    <field name="implied_ids" eval="[(4, ref('ngo_grants.group_grant_viewer'))]"/>
</record>
```

### Model access: `addons/ngo_grants/security/ir.access.csv`

```csv
id,name,model_id:id,group_id:id,perm_read,perm_write,perm_create,perm_unlink
access_ngo_grant_viewer,ngo.grant.viewer,ngo_grants.model_ngo_grant,ngo_grants.group_grant_viewer,1,0,0,0
access_ngo_grant_manager,ngo.grant.manager,ngo_grants.model_ngo_grant,ngo_grants.group_grant_manager,1,1,1,0
```

These are the standard Odoo access CSV columns. The permissions represented above are read-only for viewers and read/create/write for managers; deletion is denied to both.

### Server-side action protection: `addons/ngo_grants/models/grant.py`

```python
def action_activate(self):
    self._check_manager_access()
    for grant in self:
        grant.state = next_grant_state(grant.state, "activate")

def action_close(self):
    self._check_manager_access()
    for grant in self:
        grant.state = next_grant_state(grant.state, "close")

def _check_manager_access(self):
    if not self.env.user.has_group("ngo_grants.group_grant_manager"):
        raise UserError("Only Grant Managers can change a grant's status.")
```

The actual implementation catches invalid state transitions and reports them as `UserError`. Keep that behavior and the existing grant validation unchanged when modifying these methods.

## Reusable prompt for a task

Paste this prompt into Claude or Codex, then include the task text and acceptance criteria:

```text
Work as an implementation agent in this repository. Implement the task below completely and keep the change within its stated scope.

Before editing:
- Read applicable AGENTS.md and repository guidance.
- Inspect the relevant code, existing tests, and Git branch/worktree state.
- Translate every acceptance criterion into implementation and test coverage.

While implementing:
- Follow established project conventions and preserve existing behavior outside the task scope.
- Enforce security on the server; UI visibility restrictions alone do not satisfy authorization.
- Add or update automated tests for the acceptance criteria.
- Add a concise task record at docs/tasks/YYYY-MM-DD-short-task-name.md.
- Do not change unrelated files or claim unperformed actions.

Before finishing:
- Run applicable repository checks and tests, including the documented Docker/Odoo flow when available.
- Review the final diff and run git diff --check.
- Report changed files, behavior, checks that passed, checks that could not run and why, and any remaining blocker.
- Create the requested branch and PR if the environment permits it. State clearly if either could not be created; never claim success without evidence.

Task:
[Paste the task]

Acceptance criteria:
[Paste the acceptance criteria]

Suggested branch:
[Paste branch name]
```

## Example task record for this change

The implementation record for this example is [docs/tasks/2026-11-02-grant-access-control.md](tasks/2026-11-02-grant-access-control.md). It describes the role permissions, server-side checks, tests, scope, and verification status.
