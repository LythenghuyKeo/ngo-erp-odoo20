"""Refuse invalid historical identities before authoritative constraints load."""


def migrate(cr, version):
    # Parameterless static migration queries; report record IDs only, never PII.
    cr.execute("SELECT to_regclass('ngo_budget_line')")
    if not cr.fetchone()[0]:
        return
    cr.execute("""
        SELECT array_agg(id ORDER BY id) FROM ngo_budget_line
        GROUP BY allocation_id, category_id HAVING count(*) > 1
    """)
    duplicates = cr.fetchall()
    if duplicates:
        raise RuntimeError(
            f"NGO-17: remediate duplicate budget line IDs before upgrade: {duplicates}"
        )
    cr.execute("""
        SELECT l.id FROM ngo_budget_line l
        LEFT JOIN ngo_project_grant_allocation a ON a.id = l.allocation_id
        LEFT JOIN ngo_budget_category c ON c.id = l.category_id
        WHERE a.id IS NULL OR c.id IS NULL OR c.company_id IS DISTINCT FROM a.company_id
           OR l.amount IS NULL OR NOT (l.amount >= 0 AND l.amount < 'Infinity'::float8)
           OR l.state NOT IN ('draft', 'approved', 'closed')
        ORDER BY l.id
    """)
    invalid = cr.fetchall()
    if invalid:
        raise RuntimeError(f"NGO-17: remediate invalid budget line IDs before upgrade: {invalid}")
