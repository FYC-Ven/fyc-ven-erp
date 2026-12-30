from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    """Las retenciones de IVA ya creadas pasan a mostrar el número de su factura."""
    env = api.Environment(cr, SUPERUSER_ID, {})
    retentions = env["account.wh.iva"].search([])
    env.add_to_compute(env["account.wh.iva"]._fields["name"], retentions)
    env.flush_all()
