# Copyright 2026 BWEALTHICS LLC
# Part of l10n_ve_bw_payroll. License LGPL-3.
import re

from odoo import Command, _, fields, models
from odoo.exceptions import UserError


class HrEmployee(models.Model):
    _inherit = "hr.employee"

    l10n_ve_bank_name = fields.Char(
        string="Nombre para el banco",
        help="Como lo pide el banco: APELLIDO NOMBRE, en mayúsculas y sin acentos (máx. 35). "
             "Si se deja vacío se usa el nombre del empleado.")
    l10n_ve_account_ids = fields.One2many(
        related="work_contact_id.bank_ids", string="Cuentas de pago")

    def _ve_work_contact(self):
        """Contacto de trabajo: ahí guarda Odoo las cuentas bancarias del empleado. Lo crea si falta."""
        self.ensure_one()
        if not self.work_contact_id:
            self.work_contact_id = self.env["res.partner"].create({
                "name": self.name, "email": self.work_email or False,
                "company_id": self.company_id.id or False})
        return self.work_contact_id

    def _ve_link_account(self, account):
        """Vincula la cuenta al campo estándar del empleado (Personal > Cuentas bancarias) para que
        Odoo la reconozca (por ejemplo, en la advertencia "Empleados sin número de cuenta" del
        tablero). Detecta si es Many2many (Odoo 19) o Many2one (versiones anteriores)."""
        self.ensure_one()
        for name in ("bank_account_ids", "bank_account_id"):
            field = self._fields.get(name)
            if field is None:
                continue
            if field.type == "many2many":
                if account not in self[name]:
                    self[name] = [Command.link(account.id)]
            elif field.type == "many2one" and not self[name]:
                self[name] = account.id
            return

    def _ve_payment_account(self, use):
        """Cuenta (res.partner.bank) donde cobra este trabajador el tipo de pago `use`
        (nomina/honorarios/bonos): la marcada para ese uso y, si no la hay, la primera sin uso."""
        self.ensure_one()
        accounts = self._ve_work_contact().bank_ids.filtered("active").sorted("id")
        return (accounts.filtered(lambda a: a.l10n_ve_used_for == use)[:1]
                or accounts.filtered(lambda a: not a.l10n_ve_used_for)[:1])

    def _ve_bank_rif(self):
        """RIF sin guiones para el archivo del banco (letra + 8 dígitos + dígito verificador)."""
        self.ensure_one()
        partner = self.work_contact_id
        if partner and "rif" in partner._fields and partner.rif:
            rif = re.sub(r"[^A-Za-z0-9]", "", partner.rif).upper()
            if re.fullmatch(r"[A-Z][0-9]{9}", rif):
                return rif
        ident = re.sub(r"[^A-Za-z0-9]", "", self.identification_id or "").upper()
        letter = ident[0] if ident[:1] in ("V", "E", "J", "G", "P") else "V"
        digits = ident[1:] if ident[:1] in ("V", "E", "J", "G", "P") else ident
        if not digits.isdigit() or not 1 <= len(digits) <= 8:
            raise UserError(_("%s: la cédula «%s» no permite calcular el RIF.",
                              self.name, self.identification_id or ""))
        from stdnum.ve import rif as ve_rif  # incluido con Odoo (base_vat)
        base = letter + digits.zfill(8)
        return base + str(ve_rif.calc_check_digit(base))
