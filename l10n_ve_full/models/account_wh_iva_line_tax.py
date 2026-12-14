from odoo import api, fields, models


class AccountWhIvaLineTax(models.Model):
    _name = "account.wh.iva.line.tax"
    _description = "Línea de impuesto retenido en un comprobante de IVA"

    move_id = fields.Many2one("account.move", string="Factura", required=True, ondelete="restrict")
    id_tax = fields.Integer("ID del impuesto")
    inv_tax_id = fields.Many2one("account.tax", string="Impuesto de factura", ondelete="set null")
    wh_vat_line_id = fields.Many2one("account.wh.iva.line", string="Línea de retención de IVA", required=True, ondelete="cascade")
    tax_id = fields.Many2one("account.tax", string="Impuesto", related="inv_tax_id.tax_id", store=True, readonly=True)
    name = fields.Char(string="Nombre del Impuesto", related="inv_tax_id.name", store=True, readonly=True)
    base = fields.Float(string="Base de la factura", store=True, compute="_compute_base_amount")
    amount = fields.Float(string="Cantidad gravada", store=True, compute="_compute_base_amount")
    company_id = fields.Many2one("res.company", string="Compañía", related="inv_tax_id.company_id", store=True, readonly=True)
    amount_ret = fields.Float(
        string="Cantidad retenida", store=True, compute="_compute_amount_ret", inverse="_inverse_amount_ret"
    )
    alicuota = fields.Float("% Alícuota del impuesto")

    @api.depends("inv_tax_id")
    def _compute_base_amount(self):
        for record in self:
            convert = self.env["account.ut"].sxc(
                record.move_id.currency_id.id,
                record.move_id.company_id.currency_id.id,
                record.wh_vat_line_id.retention_id.date,
                company=record.move_id.company_id,
            )
            record.base = convert(record.base)
            record.amount = convert(record.amount)
            if record.id_tax:
                tax = self.env["account.tax"].browse(record.id_tax)
                record.name = tax.name
                record.alicuota = tax.amount

    def _inverse_amount_ret(self):
        """Permite forzar manualmente el monto retenido en retenciones a clientes (out_invoice)."""
        for record in self:
            if record.wh_vat_line_id.retention_id.type != "out_invoice" or not record.amount_ret:
                continue
            self.env.cr.execute(
                "UPDATE account_wh_iva_line_tax SET amount_ret = %s WHERE id = %s", (record.amount_ret, record.id)
            )

    @api.depends("amount", "wh_vat_line_id.wh_iva_rate")
    def _compute_amount_ret(self):
        for record in self:
            record.amount_ret = record.amount * record.wh_vat_line_id.wh_iva_rate / 100.0
