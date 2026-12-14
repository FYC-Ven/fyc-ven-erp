from odoo import api, fields, models


class AccountInventoryBookWizard(models.TransientModel):
    """Libro de Inventario (Kardex): existencia inicial, entradas y salidas del período, y saldo
    final por producto, con costo promedio — a partir del histórico real de valoración de
    inventario (account.wh.iva.line no aplica aquí, es un reporte de productos, no de impuestos)."""

    _name = "account.inventory.book.wizard"
    _description = "Libro de Inventario"

    date_start = fields.Date(string="Fecha de Inicio", required=True, default=fields.Date.context_today)
    date_end = fields.Date(string="Fecha Fin", required=True, default=fields.Date.context_today)
    product_type_filter = fields.Selection(
        [("all", "Todos los productos"), ("category", "Categoría"), ("product", "Producto")], string="Filtrar por", required=True, default="all"
    )
    category_ids = fields.Many2many("product.category", string="Categoría")
    product_ids = fields.Many2many("product.product", string="Producto", domain="[('is_storable', '=', True)]")
    company_id = fields.Many2one("res.company", required=True, default=lambda self: self.env.company)

    @api.onchange("product_type_filter")
    def _onchange_product_type_filter(self):
        if self.product_type_filter == "all":
            self.product_ids = False
            self.category_ids = False
        elif self.product_type_filter == "category":
            self.product_ids = False
        elif self.product_type_filter == "product":
            self.category_ids = False

    def action_print_pdf(self):
        self.ensure_one()
        return self.env.ref("l10n_ve_full.action_report_inventory_book").report_action(self)