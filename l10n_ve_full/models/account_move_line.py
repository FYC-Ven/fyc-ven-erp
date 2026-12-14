from odoo import fields, models


class AccountMoveLine(models.Model):
    _inherit = "account.move.line"

    apply_wh = fields.Boolean(
        string="Retenido",
        help="Indica si esta línea ya fue retenida, para acumular el monto a retener el próximo mes según las líneas aún no retenidas.",
    )
    concept_id = fields.Many2one(
        "account.wh.islr.concept",
        string="Concepto de ISLR",
        ondelete="restrict",
        default=lambda self: self.env["account.wh.islr.concept"].search([("name", "=", "NO APLICA RETENCION")], limit=1),
    )
    wh_xml_id = fields.Many2one("account.wh.islr.xml.line", string="Línea XML de Retención")
