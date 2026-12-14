import re

from odoo import api, fields, models
from odoo.exceptions import UserError

RIF_RE = re.compile(r"[VEJGC]-[0-9]{8,9}-[0-9]")
EMAIL_RE = re.compile(r"\b[\w.%+-]+@[\w.-]+\.[a-zA-Z]{2,3}\b")

# Normaliza guiones "elegantes" (comunes al copiar desde Word/WhatsApp/PDF) al guion ASCII normal.
_DASH_CHARS = "‐‑‒–—−"


def _normalize_rif(value):
    if not value:
        return value
    value = value.strip().upper()
    for dash in _DASH_CHARS:
        value = value.replace(dash, "-")
    return value


class ResCompany(models.Model):
    _inherit = "res.company"

    rif = fields.Char(string="RIF")
    fax = fields.Char(string="Fax")
    ve_invoice_offset_x = fields.Float(
        string="Desplazamiento horizontal (mm)",
        help="Mueve todo lo que se imprime en la factura preimpresa hacia la derecha (positivo) o la izquierda "
             "(negativo). Sirve para ajustar el papel en la impresora.")
    ve_invoice_offset_y = fields.Float(
        string="Desplazamiento vertical (mm)",
        help="Mueve todo lo que se imprime en la factura preimpresa hacia abajo (positivo) o hacia arriba (negativo).")
    ve_invoice_bank_note = fields.Char(
        string="Cuenta para cobros en dólares",
        help="Línea que sale al pie de las facturas en dólares, por ejemplo «CUENTA EN $ 0105 0193 82 …». Si queda "
             "vacía, no se imprime.")
    allow_vat_wh_outdated = fields.Boolean(
        string="Permitir retención de IVA",
        help="Permite confirmar comprobantes de retención para anteriores o futuras fechas.",
    )
    propagate_invoice_date_to_vat_withholding = fields.Boolean(
        string="Propagar fecha de factura a retención de IVA",
        help="Propague la fecha de la factura a la retención de IVA. Por defecto está en Falso.",
    )

    # ISLR
    automatic_income_wh = fields.Boolean(
        "Retención Automática de Ingresos",
        help="Cuando sea cierto, la retención de ingresos del proveedor se validará automáticamente",
    )
    propagate_invoice_date_to_income_withholding = fields.Boolean(
        "Propague la fecha de la factura a la retención de ingresos",
        help="Propague la fecha de la factura a la retención de ingresos. Por defecto en falso",
    )

    # ITF
    calculate_wh_itf = fields.Boolean(
        "Retención automática de ITF",
        help="Cuando sea Verdadero, la Retención de la ITF se validará automáticamente",
    )
    wh_porcentage = fields.Float("Porcentaje ITF", default=2, help="El porcentaje a aplicar para retener")
    account_wh_itf_id = fields.Many2one(
        "account.account",
        string="Cuenta ITF",
        help="Esta cuenta se utilizará en lugar de la predeterminada para generar el asiento del ITF",
    )

    # IGTF Divisa
    aplicar_igtf_divisa = fields.Boolean(
        "Retención de IGTF Divisa",
        help="Cuando sea Verdadero, la Retención de la IGTF Cliente estará disponible en el pago de factura",
    )
    igtf_divisa_porcentage = fields.Float("% IGTF Divisa", help="El porcentaje a aplicar para retener")
    account_debit_wh_igtf_id = fields.Many2one(
        "account.account",
        string="Cuenta Recibos IGTF",
        help="Esta cuenta se utilizará en lugar de la predeterminada para generar el asiento del IGTF Divisa",
    )
    account_credit_wh_igtf_id = fields.Many2one(
        "account.account",
        string="Cuenta Pagos IGTF",
        help="Esta cuenta se utilizará en lugar de la predeterminada para generar el asiento del IGTF Divisa",
    )

    representante_legal = fields.Char(string="Representante Legal")
    representante_cedula = fields.Char(string="Cédula Representante Legal")
    firma_representante = fields.Binary(string="Firma Representante Legal")

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get("rif"):
                vals["rif"] = _normalize_rif(vals["rif"])
        companies = super().create(vals_list)
        for company in companies:
            if company.rif:
                company._check_rif_format(company.rif)
                company._check_rif_duplicate(company.rif)
                company.partner_id.vat = company.rif
            if company.email:
                company._check_email_format(company.email)
        return companies

    def write(self, vals):
        if vals.get("rif"):
            vals["rif"] = _normalize_rif(vals["rif"])
        res = super().write(vals)
        if vals.get("rif"):
            self._check_rif_format(vals["rif"])
            self._check_rif_duplicate(vals["rif"])
            for company in self:
                company.partner_id.vat = company.rif
        if vals.get("email"):
            self._check_email_format(vals["email"])
        return res

    def _check_rif_format(self, rif):
        if not RIF_RE.fullmatch(_normalize_rif(rif)):
            raise UserError(
                "El rif tiene el formato incorrecto. Ej: V-01234567-8, E-01234567-8, "
                "J-01234567-8 o G-01234567-8. Por favor verifique el formato e intente de nuevo."
            )

    def _check_rif_duplicate(self, rif):
        duplicate = self.env["res.company"].search([("rif", "=", rif), ("id", "not in", self.ids)], limit=1)
        if duplicate:
            raise UserError("Ya existe una compañía registrada con el rif: %s" % rif)

    def _check_email_format(self, email):
        if not EMAIL_RE.search(email):
            raise UserError("El email es incorrecto. Ej: cuenta@dominio.xxx. Por favor intente de nuevo")
