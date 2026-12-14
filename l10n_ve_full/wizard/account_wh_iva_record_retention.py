from odoo import fields, models
from odoo.exceptions import UserError


class AccountWhIvaRecordRetention(models.TransientModel):
    _name = "account.wh.iva.record.retention"
    _description = "Registro manual de retención de IVA"

    invoice_ids = fields.Many2many("account.move", string="Facturas")
    control_number = fields.Char(string="Número de Comprobante")
    partner_id = fields.Many2one("res.partner", string="Socio", required=True)

    def _generate_retention(self):
        """Genera manualmente la retención de IVA de las facturas seleccionadas que aún no
        la tengan (útil cuando la factura se confirmó antes de marcar al socio como agente
        de retención, o cuando se canceló la retención automática)."""
        if not self.partner_id.wh_iva_agent:
            raise UserError("El socio debe estar registrado como agente de retención de IVA.")
        for invoice in self.invoice_ids:
            if invoice.state != "posted" or not invoice._withholdable_tax():
                continue
            has_single_zero_tax_line = any(
                len(line.tax_ids) == 1 and any(tax.amount == 0 for tax in line.tax_ids) for line in invoice.line_ids
            )
            if not (invoice.company_id.partner_id.wh_iva_agent and invoice.partner_id.wh_iva_agent) or has_single_zero_tax_line:
                continue
            invoice.check_document_date()
            invoice.check_invoice_dates()
            if invoice.check_wh_apply():
                invoice.check_withholdable()
                invoice.action_wh_iva_supervisor()
                invoice.action_wh_iva_create()
                if self.control_number:
                    invoice.wh_iva_id.number = self.control_number

    def generate_retention_iva(self):
        if not (self.control_number or "").strip():
            raise UserError(
                "Escriba el «Número de Comprobante» de la retención que entregó el cliente.")
        return self._generate_retention()

    def generate_retention_supplier(self):
        return self._generate_retention()
