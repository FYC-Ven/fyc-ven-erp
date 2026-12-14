# Copyright 2026 BWEALTHICS LLC
# Part of l10n_ve_bw_payroll. License LGPL-3.
from odoo import fields, models


class HrSalaryRule(models.Model):
    _inherit = "hr.salary.rule"

    l10n_ve_currency = fields.Selection(
        [("company", "Moneda de la compañía (Bs)"),
         ("usd", "USD (se paga en Bs a la tasa de la corrida)")],
        string="Moneda del concepto", default="company", required=True,
        help="Moneda en que está EXPRESADO el monto del concepto. Todo se paga "
             "y se contabiliza en la moneda de la compañía: los conceptos en "
             "USD se convierten a la tasa de la fecha de pago del recibo, y el "
             "recibo conserva el monto original.")

    # Cada flag define la pertenencia del concepto a una base legal
    # venezolana. Agregar un concepto nuevo = marcar sus flags; ninguna
    # regla de deducción se toca (ver hr_payslip._ve_base).
    l10n_ve_salarial = fields.Boolean(
        string="Salarial (cotiza IVSS/RPE/FAOV)",
        help="Percepción de carácter salarial (art. 104 LOTTT): integra la "
             "base de cotización de IVSS, RPE y FAOV.")
    # ponytail: sin consumidor en v1 — semilla para vacaciones/bono
    # vacacional (v2); _ve_base('normal') aún no se llama.
    l10n_ve_in_salario_normal = fields.Boolean(
        string="Salario normal",
        help="Integra el salario normal (base de vacaciones, bono vacacional "
             "y referencia del art. 104 LOTTT).")
    l10n_ve_in_inces_base = fields.Boolean(
        string="Base INCES 2%",
        help="Integra la base del aporte patronal INCES (salario normal sin "
             "horas extras ni remuneraciones accidentales).")
    l10n_ve_in_islr_base = fields.Boolean(
        string="Gravable ISLR",
        help="Integra la base de la retención de ISLR según el % del AR-I.")
    l10n_ve_in_pension_base = fields.Boolean(
        string="Base CEPP 9%",
        help="Integra la base de la Contribución Especial de Protección de "
             "las Pensiones (todo pago, salarial o no, incluida la cesta ticket).")

    l10n_ve_concept_id = fields.Many2one(
        "l10n.ve.payroll.concept", string="Concepto adicional", ondelete="cascade", index=True,
        help="Concepto creado por el usuario desde los ajustes de la prenómina; esta regla se "
             "genera y se mantiene sola.")

    def _compute_rule(self, localdict):
        """Aplica los ajustes manuales (modificar/quitar) del recibo sobre el monto calculado.
        Como se intercepta aquí, las reglas posteriores (GROSS, deducciones de ley, NET) parten
        del monto ya ajustado y todo queda consistente."""
        amount, qty, rate = super()._compute_rule(localdict)
        slip = localdict.get("payslip")
        slip = getattr(slip, "dict", slip)
        if getattr(slip, "_name", None) != "hr.payslip":
            return amount, qty, rate
        adj = slip.l10n_ve_adjust_ids.filtered(
            lambda a: a.kind in ("modify", "remove") and a.rule_id == self)[:1]
        if not adj:
            return amount, qty, rate
        if adj.kind == "remove":
            return 0.0, 1.0, 100.0
        return adj._signed_value(), 1.0, 100.0
