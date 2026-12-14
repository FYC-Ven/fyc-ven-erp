from odoo import api, fields, models
from odoo.exceptions import UserError


class AccountWhIvaLine(models.Model):
    _name = "account.wh.iva.line"
    _description = "Detalle de retención IVA"

    @api.model
    def _get_type(self):
        return self._context.get("move_type")

    name = fields.Char(string="Descripción", required=True, help="Descripción de la línea de la retención de IVA")
    retention_id = fields.Many2one("account.wh.iva", string="Retención de IVA", ondelete="cascade")
    invoice_id = fields.Many2one(
        "account.move", string="Factura", required=True, domain="[('move_type', 'in', ('out_invoice', 'in_invoice'))]", ondelete="restrict"
    )
    supplier_invoice_number = fields.Char(string="Número de factura del proveedor", related="invoice_id.supplier_invoice_number", store=True)
    nro_ctrl = fields.Char("Número de Control", related="invoice_id.nro_ctrl", store=True)
    tax_line = fields.One2many("account.wh.iva.line.tax", "wh_vat_line_id", string="Impuestos")
    amount_tax_ret = fields.Float(string="Importe del Impuesto", compute="_compute_amount_all")
    base_ret = fields.Float(string="Base para la Retención de IVA", compute="_compute_amount_all")
    move_id = fields.Many2one("account.move", string="Asiento contable", ondelete="restrict")
    fb_id = fields.Many2one("account.fiscal.book", string="Libro Fiscal", copy=False, help="Libro fiscal donde está registrada esta retención de IVA.")
    wh_iva_rate = fields.Float(string="Tasa de retención de IVA")
    date = fields.Date(string="Fecha del Vale", related="retention_id.date")
    date_ret = fields.Date(string="Fecha Contable", related="retention_id.date_ret")
    state = fields.Selection(related="retention_id.state", readonly=True)
    type = fields.Selection(
        [
            ("out_invoice", "Factura de Cliente"),
            ("out_refund", "Nota de Crédito"),
            ("out_debit", "Nota de Débito"),
            ("in_invoice", "Factura de Proveedor"),
            ("in_refund", "Nota de Crédito"),
            ("in_debit", "Nota de Débito"),
        ],
        string="Tipo de Factura",
        default=_get_type,
    )
    check_false = fields.Boolean("false")

    _ret_fact_uniq = models.Constraint(
        "unique (invoice_id)",
        "La factura ya está asignada a un comprobante de retención, no puede asignarse dos veces!",
    )

    @api.onchange("invoice_id")
    def _onchange_invoice_id(self):
        if self.invoice_id:
            self.type = self.invoice_id.move_type

    def load_taxes(self):
        """Limpia y vuelve a cargar las líneas de impuesto retenidas de la factura."""
        tax_line_obj = self.env["account.wh.iva.line.tax"]
        partner_obj = self.env["res.partner"]
        for line in self:
            if not line.invoice_id:
                continue
            rate = (
                partner_obj._find_accounting_partner(line.invoice_id.company_id.partner_id).wh_iva_rate
                if line.retention_id.type in ("out_invoice", "out_refund", "out_debit")
                else partner_obj._find_accounting_partner(line.invoice_id.partner_id).wh_iva_rate
            )
            line.write({"wh_iva_rate": rate, "retention_id": line.invoice_id.wh_iva_id.id})

            for invoice_line in line.invoice_id.invoice_line_ids:
                for tax in invoice_line.tax_ids:
                    total = float(invoice_line.price_total)
                    subtotal = float(invoice_line.price_subtotal)
                    if tax.appl_type in ("general", "reducido", "adicional"):
                        tax_line_obj.create(
                            {
                                "wh_vat_line_id": line.id,
                                "id_tax": tax.id,
                                "inv_tax_id": tax.id,
                                "move_id": line.invoice_id.id,
                                "base": subtotal,
                                "amount": total - subtotal,
                            }
                        )
                    elif tax.appl_type in ("exento", "sdcf"):
                        tax_line_obj.create(
                            {
                                "wh_vat_line_id": line.id,
                                "id_tax": tax.id,
                                "inv_tax_id": tax.id,
                                "move_id": line.invoice_id.id,
                                "base": subtotal,
                                "amount": 0,
                            }
                        )
        return True

    @api.depends("tax_line.amount_ret", "tax_line.base")
    def _compute_amount_all(self):
        for line in self:
            line.amount_tax_ret = sum(line.tax_line.mapped("amount_ret"))
            line.base_ret = sum(line.tax_line.mapped("base"))
            line.check_false = bool(line.create_date)
