from odoo import api, fields, models


class AccountWhIslrConcept(models.Model):
    _name = "account.wh.islr.concept"
    _description = "Concepto de retención de ISLR"

    name = fields.Char(string="Concepto de Retención", required=True, help="Ej: Honorarios Profesionales, Comisiones, etc.")
    codigo = fields.Char(string="Código")
    withholdable = fields.Boolean(string="A Retener", default=True, help="Indica si este concepto está sujeto a retención.")
    rate_ids = fields.One2many("account.wh.islr.rates", "concept_id", string="Tasas")
    user_id = fields.Many2one("res.users", string="Responsable", default=lambda self: self.env.user)
    rate_codes = fields.Char(
        string="Códigos SENIAT", compute="_compute_rate_codes",
        help="Códigos de concepto de las tasas de este concepto, sin repetir y separados por coma.")

    @api.depends("rate_ids.code")
    def _compute_rate_codes(self):
        for concept in self:
            codes = sorted({(code or "").strip() for code in concept.rate_ids.mapped("code")} - {""})
            concept.rate_codes = ", ".join(codes)
