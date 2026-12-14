# Copyright 2026 BWEALTHICS LLC
# Part of l10n_ve_bw_payroll. License LGPL-3.
import re

from odoo import _, api, fields, models
from odoo.exceptions import ValidationError

from .payroll_bank import PAYMENT_USES


class ResBank(models.Model):
    """El banco del catálogo de Contabilidad pasa a ser el MISMO que usa la nómina."""
    _inherit = "res.bank"

    l10n_ve_sudeban_code = fields.Char(
        string="Código SUDEBAN", size=4, copy=False,
        help="4 dígitos con que empiezan las cuentas de este banco (Banesco 0134, Mercantil 0105). "
             "La nómina lo usa para saber a qué archivo TXT va cada pago.")

    _sudeban_code_uniq = models.Constraint(
        "unique(l10n_ve_sudeban_code)", "Ya hay un banco con ese código SUDEBAN.")

    @api.constrains("l10n_ve_sudeban_code")
    def _check_l10n_ve_sudeban_code(self):
        for bank in self:
            if bank.l10n_ve_sudeban_code and not re.fullmatch(r"[0-9]{4}", bank.l10n_ve_sudeban_code):
                raise ValidationError(_("El código SUDEBAN debe tener 4 dígitos."))


class ResPartnerBank(models.Model):
    """Cuenta bancaria estándar de Odoo (también la de los empleados, en su contacto de trabajo)."""
    _inherit = "res.partner.bank"

    l10n_ve_used_for = fields.Selection(
        PAYMENT_USES, string="Usada para",
        help="Tipo de pago que se deposita en esta cuenta. Vacío = cualquier tipo de pago que no "
             "tenga una cuenta propia.")
    l10n_ve_bank_code = fields.Char(
        string="Código del banco", compute="_compute_l10n_ve_bank_code")
    l10n_ve_employee_id = fields.Many2one(
        "hr.employee", string="Trabajador", compute="_compute_l10n_ve_employee_id")

    def _ve_digits(self):
        self.ensure_one()
        return re.sub(r"\D", "", self.acc_number or "")

    @api.depends("acc_number", "bank_id.l10n_ve_sudeban_code")
    def _compute_l10n_ve_bank_code(self):
        for acc in self:
            acc.l10n_ve_bank_code = acc.bank_id.l10n_ve_sudeban_code or acc._ve_digits()[:4]

    @api.depends("partner_id")
    def _compute_l10n_ve_employee_id(self):
        Employee = self.env["hr.employee"].sudo().with_context(active_test=False)
        for acc in self:
            acc.l10n_ve_employee_id = (
                Employee.search([("work_contact_id", "=", acc.partner_id.id)], limit=1)
                if acc.partner_id else False)

    @api.constrains("acc_number", "l10n_ve_used_for")
    def _check_l10n_ve_payment_account(self):
        for acc in self:
            if acc.l10n_ve_used_for and len(acc._ve_digits()) != 20:
                raise ValidationError(_(
                    "Una cuenta para pagos de nómina debe tener exactamente 20 dígitos."))
