# Date-pinned official Odoo 20 image; review base image updates deliberately.
FROM odoo:20.0-20261015

# Bake our own addons into the image so CI and deployed artifacts use identical code.
COPY --chown=odoo:odoo addons/ /mnt/extra-addons/
COPY --chown=odoo:odoo docker/start-odoo.sh /opt/ngo/start-odoo.sh

# Base image already runs as the unprivileged 'odoo' user.
ENTRYPOINT ["/bin/bash", "/opt/ngo/start-odoo.sh"]
CMD ["odoo"]
