from odoo import SUPERUSER_ID, api

from odoo.addons.l10n_ve_full.hooks import fix_iva_accounts_and_taxes


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    fix_iva_accounts_and_taxes(env)
