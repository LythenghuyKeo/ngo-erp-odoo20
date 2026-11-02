# Grant Access Control

Implemented role based access control for the `ngo_grants` module.

## Changes

- Added **Grant Viewer** and **Grant Manager** groups. Grant Manager implies Grant Viewer.
- Replaced broad internal-user grant access with explicit read-only viewer and read/create/write manager access. Neither role can delete grants.
- Restricted activation and closure buttons to Grant Managers and enforced the same authorization inside both server-side action methods.
- Added Odoo ORM tests for viewer, manager, and unprivileged-user access, including attempted status changes.
- Kept the existing grant validation rules unchanged.

## Authorization flow

```mermaid
flowchart TD
    U[User requests grant operation] --> G{Grant group assigned?}
    G -->|Neither| N[Denied: no model access]
    G -->|Viewer| V[Read allowed]
    V --> O{Operation}
    O -->|Read| R[Grant data returned]
    O -->|Create or write| D[Denied by model access]
    O -->|Activate or close| C[Server checks Manager group]
    G -->|Manager implies Viewer| M[Read, create, and write allowed]
    M --> O
    C -->|Viewer| X[Denied with UserError]
    C -->|Manager| S[Existing state transition rules run]
    S --> R
```

The form hides status action buttons from viewers for usability. Authorization is enforced in the model methods as well, so calling an action directly cannot bypass the role check.

## Code examples

Groups in `addons/ngo_grants/security/grant_security.xml`:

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

Model permissions in `addons/ngo_grants/security/ir.access.csv` (read, write, create, delete order):

```csv
id,name,model_id,group_id/id,read,write,create,delete
access_ngo_grant_viewer,ngo.grant.viewer,model_ngo_grant,ngo_grants.group_grant_viewer,1,0,0,0
access_ngo_grant_manager,ngo.grant.manager,model_ngo_grant,ngo_grants.group_grant_manager,1,1,1,0
```

Server-side authorization in `addons/ngo_grants/models/grant.py`:

```python
def action_activate(self):
    self._check_manager_access()
    for grant in self:
        try:
            grant.state = next_grant_state(grant.state, "activate")
        except ValueError as exc:
            raise UserError(str(exc)) from exc

def action_close(self):
    self._check_manager_access()
    for grant in self:
        try:
            grant.state = next_grant_state(grant.state, "close")
        except ValueError as exc:
            raise UserError(str(exc)) from exc

def _check_manager_access(self):
    if not self.env.user.has_group("ngo_grants.group_grant_manager"):
        raise UserError("Only Grant Managers can change a grant's status.")
```

The snippets are representative of the implementation; the model keeps its existing grant validation and state-transition behavior.

## Verification

Static validation, Python compilation, Ruff checks, and `git diff --check` passed. The Docker Odoo integration tests could not run because local `.env` credentials were not present. CI is configured to run the addon tests and build the Docker-based Odoo 20 environment.

## Scope

Grant model permissions only. Project-specific and multi-company record rules are not included.
