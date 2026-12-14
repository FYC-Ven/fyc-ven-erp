from odoo import fields, models


class AccountWhIslrRates(models.Model):
    _name = "account.wh.islr.rates"
    _description = "Tasa de retención de ISLR"

    name = fields.Char(string="Tasa", help="Tipo de persona: PJDO, PJND, PNRE o PNNR")
    code = fields.Char(string="Código de Concepto", size=3, required=True)
    base = fields.Float(string="% Base Imponible", required=True, help="Porcentaje de la cantidad sobre la cual aplicar la retención")
    minimum = fields.Float(string="Mínimo (UT)", required=True, help="Cantidad mínima en Unidades Tributarias a partir de la cual aplica la retención")
    wh_perc = fields.Float(string="% de la Cantidad", required=True, help="Porcentaje que se aplica a la base imponible para obtener el monto a retener")
    subtract = fields.Float(string="Sustracción (UT)", required=True, help="Cantidad en Unidades Tributarias a restar del monto a retener")
    residence = fields.Boolean(string="Residente", help="Indica si la tasa aplica a un residente fiscal")
    nature = fields.Boolean(string="Persona Natural", help="Indica si la tasa aplica a una persona natural (vs. jurídica)")
    concept_id = fields.Many2one("account.wh.islr.concept", string="Concepto de Retención", ondelete="cascade")
    rate2 = fields.Boolean(string="Tasa Progresiva", help="Tasa acumulativa por unidades tributarias (no soportada actualmente)")
