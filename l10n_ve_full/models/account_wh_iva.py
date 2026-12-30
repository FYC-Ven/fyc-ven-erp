import re
import time

from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError

CUSTOMER_TYPES = ("out_invoice", "out_refund", "out_debit")
SUPPLIER_TYPES = ("in_invoice", "in_refund", "in_debit")
SUPPLIER_SEQUENCE = "purchase.account.wh.iva.sequence"


class AccountWhIva(models.Model):
    _name = "account.wh.iva"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _description = "Retención de IVA"
    _check_company_auto = True

    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)
        records._partner_invoice_check()
        return records

    def name_get(self):
        result = []
        for record in self:
            if record.number and record.state == "done":
                result.append((record.id, "%s (%s)" % (record.number, record.name)))
            else:
                result.append((record.id, record.name or ""))
        return result

    @api.model
    def _get_type(self):
        return self._context.get("move_type")

    @api.model
    def _get_journal(self):
        move_type = self._context.get("default_type") or self._context.get("type")
        if move_type in ("out_invoice", "out_refund", "out_debit"):
            return self.env["account.journal"].search([("type", "=", "sale"), ("code", "=", "RIV")], limit=1)
        if move_type in ("in_invoice", "in_refund", "in_debit"):
            return self.env["account.journal"].search([("type", "=", "purchase"), ("code", "=", "RIC")], limit=1)
        return self.env["account.journal"]

    @api.model
    def _get_fortnight(self):
        return "False" if time.strftime("%d") <= "07" else "True"

    @api.model
    def _get_currency(self):
        return self.env.company.currency_id.id

    def action_cancel(self):
        self._check_reconciled_move()
        self._cancel_move()
        self.clear_wh_lines()
        self.write({"amount_base_ret": 0, "total_tax_ret": 0, "state": "cancel"})
        return True

    def _check_reconciled_move(self):
        """Impide cancelar si el comprobante ya está conciliado en otra factura además de la propia."""
        for retention in self:
            for line in retention.wh_lines:
                reconciled_lines = self.env["account.move.line"].search(
                    [("move_id", "=", line.move_id.id), ("reconciled", "=", True)]
                )
                if not reconciled_lines:
                    continue
                move_name = reconciled_lines[0].move_name
                same_move_lines = self.env["account.move.line"].search([("move_name", "=", move_name)])
                if len(same_move_lines) <= 1:
                    raise ValidationError(
                        "El comprobante ya tiene una aplicación en la factura %s, debe desconciliar el "
                        "comprobante para poder cancelar" % line.invoice_id.name
                    )
        return True

    def _cancel_move(self):
        """Anula los asientos contables asociados a la retención."""
        for retention in self:
            if retention.state == "done":
                for line in retention.wh_lines:
                    if line.move_id:
                        line.move_id.button_draft()
                        line.move_id.button_cancel()
            retention.write({"state": "cancel"})
        return True

    def set_to_draft(self):
        self.write({"state": "draft"})
        return True

    def check_wh_taxes(self):
        """Verifica que ningún impuesto retenga más de lo que corresponde a su factura."""
        for retention in self:
            for line in retention.wh_lines:
                for tax in line.tax_line:
                    if tax.amount_ret > tax.amount:
                        raise UserError(
                            "El importe retenido (%s, %s%%) debe ser inferior al importe del impuesto (%s)."
                            % (tax.amount_ret, line.wh_iva_rate, tax.amount)
                        )
        return True

    def check_vat_wh(self):
        """Verifica que todas las líneas de retención tengan impuestos cargados."""
        for retention in self:
            if retention.type == "out_invoice" and (not retention.date or not retention.date_ret):
                raise UserError("Debe indicar: Fecha de contabilidad y (o) Fecha del comprobante")
            missing = retention.wh_lines.filtered(lambda line: not line.tax_line)
            if missing:
                note = "Las siguientes facturas aún no se han retenido:\n\n"
                for line in missing:
                    note += "* %s, %s, %s\n" % (line.invoice_id.name, line.invoice_id.nro_ctrl, line.invoice_id.supplier_invoice_number)
                note += "\nPor favor, cargue los impuestos a retener e intente nuevamente"
                raise UserError(note)
        return True

    def check_invoice_nro_ctrl(self):
        for retention in self:
            missing = retention.wh_lines.filtered(lambda line: not line.invoice_id.nro_ctrl)
            if missing:
                note = "Las siguientes facturas no serán retenidas:\n\n"
                for line in missing:
                    note += "* %s, %s\n" % (line.invoice_id.name, line.invoice_id.supplier_invoice_number)
                note += "\nPor favor, escriba el número de control e intente nuevamente"
                raise UserError(note)
        return True

    def write_wh_invoices(self):
        for retention in self:
            if retention.type in ("out_invoice", "out_refund", "out_debit", "in_debit", "in_invoice", "in_refund"):
                for line in retention.wh_lines:
                    line.invoice_id.write({"wh_iva_id": retention.id})
        return True

    def _check_partner(self):
        """Verifica que el socio esté marcado como agente de retención de IVA."""
        partner_obj = self.env["res.partner"]
        for retention in self:
            partner = retention.partner_id if retention.type in ("out_invoice", "out_refund") else retention.company_id.partner_id
            if not partner_obj._find_accounting_partner(partner).wh_iva_agent:
                raise ValidationError("El socio debe ser agente de retención de IVA.")

    def write(self, vals):
        res = super().write(vals)
        self._partner_invoice_check()
        return res

    def action_move_create(self):
        """Crea los asientos contables asociados a la retención y concilia con la factura."""
        for retention in self:
            for line in retention.wh_lines:
                if line.move_id or line.invoice_id.wh_iva:
                    raise UserError("Factura ya retenida! Debe omitir la siguiente factura %s" % line.invoice_id.name)
            for line in retention.wh_lines:
                invoice = line.invoice_id
                if invoice.move_type in ("in_invoice", "in_refund", "in_debit"):
                    name = "COMP. RET. IVA %s Doc. %s" % (retention.number or "", invoice.supplier_invoice_number or "")
                else:
                    name = "COMP. RET. IVA %s Doc. %s" % (retention.number or "", invoice.name or "")

                wh_iva_tax_lines = self.env["account.wh.iva.line.tax"].search([("wh_vat_line_id", "=", line.id)])
                ret_move = invoice.ret_and_reconcile(
                    abs(line.amount_tax_ret),
                    retention.account_id,
                    retention.journal_id.id,
                    False,
                    False,
                    retention.date_ret,
                    name,
                    wh_iva_tax_lines,
                    "wh_iva",
                )
                line.write({"move_id": ret_move.id})
                if invoice.move_type in ("out_invoice", "out_refund", "in_invoice", "in_refund", "out_debit"):
                    invoice.write({"wh_iva_id": retention.id})
        return True

    def clear_wh_lines(self):
        """Limpia las líneas del comprobante y la referencia en las facturas."""
        if not self.ids:
            return True
        lines = self.env["account.wh.iva.line"].search([("retention_id", "in", self.ids)])
        tax_lines = self.env["account.wh.iva.line.tax"].search([("wh_vat_line_id", "in", lines.ids)])
        invoices = lines.mapped("invoice_id")
        tax_lines.unlink()
        lines.unlink()
        if invoices:
            invoices.write({"wh_iva_id": False, "wh_iva": False})
        return True

    def _partner_invoice_check(self):
        """Verifica que todas las facturas del comprobante sean del mismo socio."""
        partner_obj = self.env["res.partner"]
        for retention in self:
            mismatched = []
            for line in retention.wh_lines:
                acc_partner = partner_obj._find_accounting_partner(line.invoice_id.partner_id)
                if acc_partner.id != retention.partner_id.id:
                    mismatched.append(line.invoice_id.name or "")
            if mismatched:
                raise UserError("Facturas incorrectas: las siguientes facturas no son del socio seleccionado: %s" % "\n".join(mismatched))
        return True

    def compute_amount_wh(self):
        for retention in self:
            retention.wh_lines.load_taxes()
        return True

    def _check_tax_iva_lines(self):
        """Impide cancelar si el comprobante ya se incluyó en un TXT de IVA que no esté en borrador."""
        txt_lines = self.env["account.wh.iva.txt.line"].search(
            [("txt_id.state", "!=", "draft"), ("voucher_id", "in", self.ids)]
        )
        if not txt_lines:
            return True
        note = "El siguiente documento TXT de IVA debe pasar a Borrador antes de cancelar este comprobante:\n\n"
        for txt in txt_lines.txt_id:
            note += "%s\n" % txt.name
        raise UserError(note)

    def cancel_check(self):
        return bool(self._check_tax_iva_lines())

    @api.model
    def _validate_customer_number(self, number):
        """El comprobante de retención de un cliente lo emite el cliente: su número no se genera aquí,
        hay que escribirlo, con los 14 dígitos (año, mes y 8 de correlativo). Devuelve el número limpio."""
        number = (number or "").strip()
        if not number:
            raise UserError(
                "Escriba el «Número de Comprobante» de la retención que entregó el cliente "
                "antes de confirmar.")
        if not re.fullmatch(r"[0-9]{14}", number):
            raise UserError(
                "El «Número de Comprobante» del cliente debe tener 14 dígitos (año, mes y 8 de correlativo), "
                "sin guiones ni espacios. Se escribió «%s»." % number)
        return number

    def _check_customer_number(self):
        for retention in self:
            if retention.type in CUSTOMER_TYPES:
                number = self._validate_customer_number(retention.number)
                if number != retention.number:
                    retention.number = number

    def confirm_check(self):
        """Valida y confirma el comprobante de retención, generando su asiento contable."""
        self._check_customer_number()
        self.check_wh_lines()
        self.check_invoice_nro_ctrl()
        self.check_vat_wh()
        self.check_wh_taxes()
        self.write_wh_invoices()

        # el número de un proveedor se asigna antes del asiento, que lo lleva en su referencia
        if self.type in SUPPLIER_TYPES:
            number = self._supplier_number()
            self.write({"number": number, "number_2": number})

        self.action_move_create()
        self.write({"state": "done"})
        self.wh_lines.invoice_id.write({"wh_iva": True, "iva_number_asignado": self.number})
        return True

    def _supplier_number(self):
        """Número del comprobante de un proveedor. Facturas, notas de débito y de crédito comparten un
        solo correlativo, con el año y el mes de la fecha contable. Si el comprobante o su factura ya
        tuvieron número (se canceló y se rehace) se reutiliza, salvo que otro vigente lo esté usando."""
        self.ensure_one()
        for number in [self.number_2] + self.wh_lines.invoice_id.mapped("iva_number_asignado"):
            if number and not self.sudo().search_count(
                    [("id", "!=", self.id), ("number", "=", number),
                     ("type", "in", SUPPLIER_TYPES), ("state", "!=", "cancel")]):
                return number
        date = fields.Date.to_string(self.date_ret or fields.Date.context_today(self))
        number = self.env["ir.sequence"].with_company(self.company_id).with_context(
            ir_sequence_date=date).next_by_code(SUPPLIER_SEQUENCE, sequence_date=date)
        if not number:
            raise UserError("Falta la secuencia del comprobante de retención de IVA de proveedores.")
        return number

    def check_wh_lines(self):
        for retention in self:
            if not retention.wh_lines:
                raise UserError("Faltan líneas de retención!")
        return True

    def copy(self, default=None):
        default = dict(default or {})
        for record in self:
            if record.type == "in_invoice":
                raise UserError("No puedes duplicar este documento!")
        default.update({"state": "draft", "number": False, "wh_lines": []})
        return super().copy(default)

    def unlink(self):
        for retention in self:
            if retention.state != "cancel":
                raise UserError("El documento de retención debe estar en estado Cancelado para poder ser eliminado.")
            retention.clear_wh_lines()
        return super().unlink()

    number_2 = fields.Char("Número respaldo", copy=False)
    name = fields.Char(
        string="N° de Factura", compute="_compute_name", store=True, readonly=False, tracking=True,
        help="Número de la factura objeto de la retención",
    )
    number = fields.Char(string="Número de Comprobante", help="Número de Retención de IVA", tracking=True)
    type = fields.Selection(
        [
            ("out_invoice", "Factura de Cliente"),
            ("out_refund", "Nota de Crédito"),
            ("out_debit", "Nota de Débito"),
            ("in_invoice", "Factura de Proveedor"),
            ("in_refund", "Nota de Crédito"),
            ("in_debit", "Nota de Débito"),
        ],
        default=_get_type,
        readonly=True,
        help="Tipo de retención",
        tracking=True,
    )
    state = fields.Selection(
        [("draft", "Borrador"), ("confirmed", "Confirmado"), ("done", "Realizado"), ("cancel", "Cancelado")],
        string="Estado",
        readonly=True,
        default="draft",
        tracking=True,
    )
    date_ret = fields.Date(string="Fecha Contable", help="Mantener vacío para usar la fecha actual")
    date = fields.Date(string="Fecha del Vale", help="Emisión / Fecha del documento")
    account_id = fields.Many2one("account.account", string="Cuenta", help="Cuenta contable usada para esta retención.")
    currency_id = fields.Many2one("res.currency", string="Moneda", default=_get_currency)
    period_id = fields.Date(string="Periodo")
    company_id = fields.Many2one("res.company", string="Compañía", readonly=True, default=lambda self: self.env.company)
    partner_id = fields.Many2one("res.partner", string="Empresa", help="Retención de cliente / proveedor")
    journal_id = fields.Many2one("account.journal", string="Diario", default=_get_journal)
    wh_lines = fields.One2many("account.wh.iva.line", "retention_id", string="Líneas de retención de IVA")
    amount_base_ret = fields.Float(string="Base", compute="_compute_amount_ret_all", store=True, help="Base para calcular el monto del impuesto")
    total_tax_ret = fields.Float(string="Monto retenido de IVA", store=True, compute="_compute_amount_ret_all")
    fortnight = fields.Selection(
        [("PS", "Primera Semana"), ("SS", "Segunda Semana"), ("TS", "Tercera Semana"), ("CS", "Cuarta Semana")],
        string="Semana",
    )
    consolidate_vat_wh = fields.Boolean(string="Consolidar Semana de Retención de IVA")
    third_party_id = fields.Many2one("res.partner", string="Socio de terceros")
    withholding_rate = fields.Float(compute="_compute_amount_ret_all", store=True)

    def _invoice_numbers(self):
        """Números de las facturas retenidas: el del proveedor en compras, el nuestro en ventas."""
        self.ensure_one()
        numbers = []
        for invoice in self.wh_lines.invoice_id:
            number = invoice.is_purchase_document() and invoice.supplier_invoice_number or invoice.name
            if number and number != "/" and number not in numbers:
                numbers.append(number)
        return numbers

    @api.depends("wh_lines.invoice_id.name", "wh_lines.invoice_id.supplier_invoice_number",
                 "wh_lines.invoice_id.move_type")
    def _compute_name(self):
        for retention in self:
            # sin facturas con número se conserva lo que hubiera
            retention.name = ", ".join(retention._invoice_numbers()) or retention.name

    @api.depends("wh_lines.amount_tax_ret", "wh_lines.base_ret")
    def _compute_amount_ret_all(self):
        for retention in self:
            retention.total_tax_ret = sum(retention.wh_lines.mapped("amount_tax_ret"))
            retention.amount_base_ret = sum(retention.wh_lines.mapped("base_ret"))
            retention.withholding_rate = retention.wh_lines[:1].wh_iva_rate
