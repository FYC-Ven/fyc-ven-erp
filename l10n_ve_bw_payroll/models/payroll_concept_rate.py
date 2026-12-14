# Copyright 2026 BWEALTHICS LLC
# Part of l10n_ve_bw_payroll. License LGPL-3.
from odoo import _, api, fields, models
from odoo.exceptions import UserError


class L10nVePayrollConceptRate(models.Model):
    """Cambio de tasa de un concepto porcentual (p. ej. la retención de ISLR): desde `date_from` el
    concepto usa esta tasa. Antes de la primera fecha rige el porcentaje del propio concepto."""
    _name = "l10n.ve.payroll.concept.rate"
    _description = "Tasa de un concepto por fecha"
    _order = "date_from desc"

    concept_id = fields.Many2one(
        "l10n.ve.payroll.concept", string="Concepto", required=True, ondelete="cascade", index=True)
    date_from = fields.Date(string="Vigente desde", required=True)
    rate = fields.Float(string="Porcentaje (%)", digits=(16, 4), required=True)

    _concept_date_uniq = models.Constraint(
        "unique(concept_id, date_from)", "Ya hay una tasa con esa fecha para este concepto.")

    @api.constrains("rate")
    def _check_rate(self):
        for line in self:
            if line.rate < 0:
                raise UserError(_("El porcentaje no puede ser negativo."))
