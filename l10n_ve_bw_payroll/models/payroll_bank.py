# Copyright 2026 BWEALTHICS LLC
# Part of l10n_ve_bw_payroll. License LGPL-3.
import re

from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError

# Códigos SUDEBAN (4 primeros dígitos de la cuenta de 20 dígitos). Solo informativo.
SUDEBAN_BANKS = {
    "0102": "Banco de Venezuela", "0105": "Mercantil", "0108": "Provincial", "0114": "Bancaribe",
    "0115": "Exterior", "0116": "BOD", "0128": "Banco Caroní", "0134": "Banesco",
    "0137": "Sofitasa", "0138": "Banco Plaza", "0151": "BFC", "0156": "100% Banco",
    "0157": "DelSur", "0163": "Banco del Tesoro", "0166": "Banco Agrícola", "0168": "Bancrecer",
    "0169": "Mi Banco", "0171": "Banco Activo", "0172": "Bancamiga", "0174": "Banplus",
    "0175": "Bicentenario", "0177": "Banfanb", "0191": "BNC",
}
PAYMENT_USES = [
    ("nomina", "Nómina (personal)"),
    ("honorarios", "Honorarios profesionales"),
    ("bonos", "Bonos"),
]


class L10nVePayrollBank(models.Model):
    """Configuración de un banco para generar el TXT de pago de nómina."""
    _name = "l10n.ve.payroll.bank"
    _inherit = ["mail.thread"]
    _description = "Banco de pago de nómina (archivo TXT)"
    _order = "name"

    name = fields.Char(string="Banco", required=True)
    bank_id = fields.Many2one(
        "res.bank", string="Banco del catálogo",
        help="El banco definido en Contabilidad > Configuración > Bancos. Al elegirlo se completan "
             "el nombre y el código.")
    active = fields.Boolean(string="Activo", default=True)
    company_id = fields.Many2one(
        "res.company", string="Compañía", required=True, default=lambda s: s.env.company)
    bank_format = fields.Selection(
        [("banesco", "Banesco — Pago a Proveedores (PAYMUL)"),
         ("mercantil", "Mercantil — Nómina")],
        string="Formato del archivo", required=True, default="banesco")
    sudeban_code = fields.Char(
        string="Código del banco", required=True, default="0134", size=4,
        help="4 primeros dígitos de las cuentas de este banco. Al archivo solo entran los "
             "trabajadores cuya cuenta empieza por este código.")
    file_prefix = fields.Char(
        string="Letra del archivo", required=True, default="b", size=1,
        help="Primera letra del nombre del archivo (b = Banesco, m = Mercantil).")
    ordenante_rif = fields.Char(
        string="RIF de la empresa", required=True, help="Sin guiones, ej. J306005773.")
    ordenante_name = fields.Char(
        string="Nombre de la empresa en el archivo", size=35,
        help="Solo Banesco: nombre del ordenante dentro del archivo. Mercantil no lo lleva.")
    debit_account = fields.Char(
        string="Cuenta a debitar", required=True, size=20,
        help="Cuenta de la empresa en este banco (20 dígitos) de la que sale el pago.")
    control_next = fields.Integer(
        string="Próximo número de control", required=True, default=1, tracking=True,
        help="Número de control del próximo archivo de este banco: va en el nombre y dentro del "
             "archivo, y sube en 1 con cada archivo generado. Es ÚNICO por banco y común a todas "
             "las compañías: al cambiarlo aquí (por ejemplo, para volver a 1 al empezar un año) "
             "cambia en todas.")
    record_seq = fields.Integer(
        string="Secuencia del registro 02", default=5,
        help="Valor fijo que el banco espera en el registro de débito (en todos los archivos "
             "de ejemplo es 5).")
    desc_code = fields.Char(
        string="Código al final de cada pago", default="42", size=3,
        help="Valor fijo que Banesco incluye al final de cada línea de pago (en todos los "
             "archivos de ejemplo es 42).")

    product_code = fields.Integer(
        string="Código del tipo de pago", default=58,
        help="Solo Mercantil: número fijo que el banco espera en la cabecera y en cada pago del "
             "archivo. En casi todos los archivos de ejemplo es 58 (y 222 en dos de 28 pagos).")

    _company_format_uniq = models.Constraint(
        "unique(company_id, bank_format)", "Ya hay un banco configurado con ese formato en la compañía.")

    @api.constrains("bank_format", "ordenante_name")
    def _check_ordenante_name(self):
        for bank in self:
            if bank.bank_format == "banesco" and not (bank.ordenante_name or "").strip():
                raise ValidationError(_(
                    "Indique el nombre de la empresa en el archivo (formato Banesco)."))

    @api.onchange("bank_format")
    def _onchange_bank_format(self):
        if self.bank_format == "mercantil":
            self.sudeban_code, self.file_prefix = "0105", "m"
        elif self.bank_format == "banesco":
            self.sudeban_code, self.file_prefix = "0134", "b"

    @api.onchange("bank_id")
    def _onchange_bank_id(self):
        if self.bank_id:
            self.name = self.name or self.bank_id.name
            if self.bank_id.l10n_ve_sudeban_code:
                self.sudeban_code = self.bank_id.l10n_ve_sudeban_code

    @api.constrains("debit_account", "sudeban_code", "ordenante_rif")
    def _check_numbers(self):
        for bank in self:
            if not re.fullmatch(r"[0-9]{20}", bank.debit_account or ""):
                raise ValidationError(_("La cuenta a debitar debe tener exactamente 20 dígitos."))
            if not re.fullmatch(r"[0-9]{4}", bank.sudeban_code or ""):
                raise ValidationError(_("El código del banco debe tener 4 dígitos."))
            if not re.fullmatch(r"[A-Z][0-9]{9}", bank.ordenante_rif or ""):
                raise ValidationError(_("El RIF va sin guiones, una letra y 9 dígitos (ej. J306005773)."))

    # --- contador de control único por banco (común a todas las compañías) ---------------------

    def _shared_counter_banks(self):
        """Configuraciones del mismo formato de TODAS las compañías: comparten el contador."""
        return self.sudo().with_context(active_test=False).search(
            [("bank_format", "in", self.mapped("bank_format"))])

    @api.model_create_multi
    def create(self, vals_list):
        banks = super().create(vals_list)
        for bank in banks:
            siblings = bank._shared_counter_banks() - bank.sudo()
            if siblings:  # una configuración nueva adopta el contador vigente del banco
                bank.sudo().with_context(skip_shared_counter=True, mail_notrack=True).control_next = max(
                    siblings.mapped("control_next"))
        return banks

    def write(self, vals):
        res = super().write(vals)
        if "control_next" in vals and not self.env.context.get("skip_shared_counter"):
            others = self._shared_counter_banks() - self.sudo()
            if others:  # corregir el contador en una compañía lo corrige en todas
                others.with_context(skip_shared_counter=True).write(
                    {"control_next": vals["control_next"]})
        return res

    def _take_control_number(self):
        """Devuelve el número de control a usar y deja listo el siguiente, para todas las
        compañías que usan este banco."""
        self.ensure_one()
        banks = self._shared_counter_banks()
        # bloquea las filas: dos archivos generados a la vez no pueden tomar el mismo número
        self.env.cr.execute(
            "SELECT id FROM l10n_ve_payroll_bank WHERE id IN %s FOR UPDATE", (tuple(banks.ids),))
        banks.invalidate_recordset(["control_next"])
        number = max(banks.mapped("control_next"))
        banks.with_context(skip_shared_counter=True, mail_notrack=True).write(
            {"control_next": number + 1})
        return number
