# Copyright 2026 BWEALTHICS LLC
# Part of l10n_ve_bw_payroll. License LGPL-3.
import re

from markupsafe import escape

from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError

from .hr_payslip import VE_BASE_FLAGS
from .ve_currency import fmt_ve

# Conceptos de ley: tocarlos exige un motivo
_LEGAL_CODE_RE = re.compile(r"^(BASIC|VE_(IVSS|RPE|FAOV|ISLR|INCES|CEPP))")
SUPPORTED_STRUCTS = ("VEREG", "VEOBR", "VEHON")


class L10nVePayslipAdjust(models.Model):
    """Ajuste manual a un recibo en borrador: agregar un concepto, o modificar/quitar uno
    calculado. Vive aparte de las líneas del recibo para sobrevivir a "Recalcular"."""
    _name = "l10n.ve.payslip.adjust"
    _description = "Ajuste de recibo de nómina"
    _order = "id"

    payslip_id = fields.Many2one(
        "hr.payslip", string="Recibo", required=True, ondelete="cascade", index=True)
    employee_id = fields.Many2one(related="payslip_id.employee_id", string="Trabajador")
    kind = fields.Selection(
        [("add", "Agregar concepto"), ("modify", "Modificar monto"), ("remove", "Quitar concepto")],
        string="Acción", required=True, default="modify")
    rule_id = fields.Many2one(
        "hr.salary.rule", string="Concepto", required=True, ondelete="restrict")
    value = fields.Float(
        string="Monto / %", digits=(16, 2),
        help="Agregar: monto, o % del sueldo base si el concepto es porcentual. "
             "Modificar: el monto nuevo (siempre positivo; el signo lo pone el tipo de concepto).")
    previous_amount = fields.Float(
        string="Monto que tenía", digits=(16, 2), readonly=True,
        help="Lo que el recibo tenía calculado para este concepto antes del ajuste.")
    reason = fields.Char(string="Motivo")
    is_legal = fields.Boolean(string="Concepto de ley", compute="_compute_is_legal")

    _slip_rule_uniq = models.Constraint(
        "unique(payslip_id, rule_id)", "Ese concepto ya tiene un ajuste en este recibo.")

    @api.depends("rule_id")
    def _compute_is_legal(self):
        for adj in self:
            rule = adj.rule_id
            adj.is_legal = bool(rule) and bool(
                _LEGAL_CODE_RE.match(rule.code or "")
                or any(rule[flag] for flag in VE_BASE_FLAGS.values()))

    @api.constrains("kind", "rule_id", "reason")
    def _check_adjust(self):
        for adj in self:
            rule = adj.rule_id
            if adj.kind == "add" and not rule.l10n_ve_concept_id:
                raise ValidationError(_("«%s» no es un concepto adicional.", rule.name))
            if adj.kind != "add":
                if rule.category_id.code in ("GROSS", "NET", "COMP"):
                    raise ValidationError(_(
                        "«%s» es un total o un aporte patronal: no se ajusta directamente.",
                        rule.name))
                if adj.is_legal and not (adj.reason or "").strip():
                    raise ValidationError(_(
                        "«%s» es un concepto de ley: indique el motivo del cambio.", rule.name))
            if rule.struct_id != adj.payslip_id.struct_id:
                raise ValidationError(_("El concepto no pertenece a la estructura del recibo."))

    # --- valor con signo ---------------------------------------------------------------------

    def _signed_value(self, basic=0.0):
        """Monto del concepto en el recibo: negativo si es deducción."""
        self.ensure_one()
        rule = self.rule_id
        amount = abs(self.value)
        concept = rule.l10n_ve_concept_id
        if concept.by_hours and self.kind == "add":  # el valor son horas
            amount *= self.payslip_id._ve_hourly_wage()
        elif concept.is_percent:
            amount = basic * amount / 100.0
        return -amount if rule.category_id.code == "DED" else amount

    # --- bitácora (chatter de la corrida) ----------------------------------------------------

    def _log(self, text):
        for adj in self:
            slip = adj.payslip_id
            target = slip.l10n_ve_run_id or slip
            if hasattr(target, "message_post"):
                target.message_post(body=escape("%s — %s" % (slip.employee_id.name, text)))

    def _describe(self):
        self.ensure_one()
        name = self.rule_id.name
        pct = self.rule_id.l10n_ve_concept_id.is_percent
        by_hours = self.rule_id.l10n_ve_concept_id.by_hours
        if self.kind == "add":
            if by_hours:
                shown = _("%s horas", fmt_ve(self.value))
            else:
                shown = _("%s %% del sueldo base", fmt_ve(self.value)) if pct else fmt_ve(self.value)
            return _("concepto agregado «%s»: %s", name, shown)
        if self.kind == "remove":
            return _("concepto «%s» quitado (tenía %s)", name, fmt_ve(self.previous_amount))
        return _("concepto «%s» modificado de %s a %s",
                 name, fmt_ve(self.previous_amount), fmt_ve(self._signed_value()))

    def _reason_text(self):
        self.ensure_one()
        return _(". Motivo: %s", self.reason) if self.reason else ""

    # --- edición solo en borrador + recálculo ------------------------------------------------

    @api.model
    def _check_payslips_adjustable(self, slips):
        for slip in slips:
            if slip.state != "draft":
                raise UserError(_(
                    "Solo se pueden ajustar recibos en borrador; el recibo de %s ya fue emitido.",
                    slip.employee_id.name))
            if slip.struct_id.code not in SUPPORTED_STRUCTS:
                raise UserError(_(
                    "Los ajustes solo aplican a recibos de Empleados, Obreros y Honorarios."))

    @api.model_create_multi
    def create(self, vals_list):
        Slip = self.env["hr.payslip"]
        Rule = self.env["hr.salary.rule"]
        self._check_payslips_adjustable(
            Slip.browse([v["payslip_id"] for v in vals_list if v.get("payslip_id")]))
        for vals in vals_list:
            slip, rule = Slip.browse(vals.get("payslip_id")), Rule.browse(vals.get("rule_id"))
            if slip and rule:
                lines = slip.line_ids.filtered(lambda l, r=rule: l.salary_rule_id == r)
                vals.setdefault("previous_amount", sum(lines.mapped("total")))
        adjusts = super().create(vals_list)
        for adj in adjusts:
            adj._log(adj._describe() + adj._reason_text())
        adjusts.payslip_id.compute_sheet()
        return adjusts

    def write(self, vals):
        self._check_payslips_adjustable(self.payslip_id)
        before = {adj.id: adj.value for adj in self}
        res = super().write(vals)
        for adj in self:
            if adj.value != before[adj.id]:
                adj._log(_("ajuste de «%s»: valor de %s a %s%s",
                           adj.rule_id.name, fmt_ve(before[adj.id]), fmt_ve(adj.value),
                           adj._reason_text()))
        self.payslip_id.compute_sheet()
        return res

    def unlink(self):
        self._check_payslips_adjustable(self.payslip_id)
        slips = self.payslip_id
        for adj in self:
            adj._log(_("ajuste de «%s» revertido", adj.rule_id.name))
        res = super().unlink()
        slips.compute_sheet()
        return res
