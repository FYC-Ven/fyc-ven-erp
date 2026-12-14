# Copyright 2026 BWEALTHICS LLC
# Part of l10n_ve_bw_payroll. License LGPL-3.
from odoo import fields, models

from .ve_currency import usd_to_company


class HrVersion(models.Model):
    _inherit = "hr.version"

    def _ve_wage_company(self, date=None):
        """Sueldo contractual en la moneda de la compañía: se expresa en la
        moneda del concepto Sueldo Base (l10n_ve_currency de la regla)."""
        self.ensure_one()
        wage = self.wage or 0.0
        basic = self.env.ref("l10n_ve_bw_payroll.rule_ve_reg_basic", raise_if_not_found=False)
        if basic and basic.l10n_ve_currency == "usd":
            company = self.company_id or self.employee_id.company_id or self.env.company
            return usd_to_company(
                self.env, company, wage, date or fields.Date.context_today(self))
        return wage

    # hr.version ya versiona por fecha en Odoo 19: cambiar el % del AR-I en
    # marzo/junio/septiembre/diciembre crea una versión nueva con su vigencia.
    l10n_ve_ari_percentage = fields.Float(
        string="% Retención ISLR (AR-I)", digits=(5, 2), tracking=True,
        groups="hr_payroll.group_hr_payroll_user",
        help="Porcentaje de retención autodeterminado por el trabajador en su "
             "AR-I vigente (Decreto 1.808). En 0, no se retiene ISLR.")
    l10n_ve_ivss_contributor = fields.Boolean(
        string="Cotiza IVSS/RPE", default=True, tracking=True,
        groups="hr_payroll.group_hr_payroll_user",
        help="Desmarcar solo para trabajadores no sujetos a cotización "
             "(p. ej. pensionados del IVSS reincorporados).")
    l10n_ve_advance_pct = fields.Float(
        string="% Adelanto de sueldo", digits=(5, 2), tracking=True,
        groups="hr_payroll.group_hr_payroll_user",
        help="Nómina quincenal: % del sueldo base mensual pagado como adelanto en la 1ª "
             "quincena. En 0 se usa el % de la compañía (Ajustes > Nómina Venezuela).")
    l10n_ve_cesta_ticket = fields.Boolean(
        string="Recibe cesta ticket", default=True, tracking=True,
        groups="hr_payroll.group_hr_payroll_user",
        help="Beneficio de alimentación (cesta ticket socialista) indexado "
             "en USD a la tasa BCV de la fecha de pago.")
