from odoo import SUPERUSER_ID, api

from odoo.addons.l10n_ve_full.hooks import fix_company_currency


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    fix_company_currency(env)
