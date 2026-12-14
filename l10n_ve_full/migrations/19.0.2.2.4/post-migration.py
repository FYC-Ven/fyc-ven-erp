"""v2.2.4: VES es la moneda de Venezuela. Pasa a VES las compañias sin asientos que sigan en VEF y
archiva VEF si ninguna compania lo usa."""
from odoo import SUPERUSER_ID, api

from odoo.addons.l10n_ve_full.hooks import fix_company_currency


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    fix_company_currency(env)
