from odoo import api, fields, models


class ProductTemplate(models.Model):
    _inherit = "product.template"

    concept_id = fields.Many2one("account.wh.islr.concept", string="Concepto de Retención ISLR", help="Concepto de retención de ISLR a aplicar al vender/comprar este producto o servicio.")

    @api.onchange("type")
    def _onchange_type_islr_concept(self):
        if self.type == "service" and not self.concept_id:
            self.concept_id = self.env["account.wh.islr.concept"].search([("withholdable", "=", False)], limit=1)
