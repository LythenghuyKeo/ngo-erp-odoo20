#!/usr/bin/env bash
set -euo pipefail

# The official image's entrypoint expects /etc/odoo/odoo.conf (via ODOO_RC).
# Create a private runtime copy containing the Odoo database-manager password.
# Do not commit secrets to odoo.conf and do not put them on the CLI.
: "${ODOO_MASTER_PASSWORD:?ODOO_MASTER_PASSWORD must be defined}"

export ODOO_RC="$(python3 - <<'PY'
import configparser
import os
import tempfile

config = configparser.ConfigParser(interpolation=None)
if not config.read('/etc/odoo/odoo.conf'):
    raise SystemExit('Missing default Odoo configuration')
if not config.has_section('options'):
    config.add_section('options')
config.set('options', 'admin_passwd', os.environ['ODOO_MASTER_PASSWORD'])
# Include the project addon directory; the official image's Odoo default addons
# stay available through Odoo's built-in addons path.
config.set('options', 'addons_path', '/mnt/extra-addons')
fd, filename = tempfile.mkstemp(prefix='ngo-odoo-', suffix='.conf')
with os.fdopen(fd, 'w') as stream:
    config.write(stream)
os.chmod(filename, 0o600)
print(filename)
PY
)"

# Preserve official entrypoint logic: PostgreSQL wait + DB args from HOST/USER/PASSWORD.
exec /entrypoint.sh "$@"
