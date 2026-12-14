from odoo import api, models
from odoo.exceptions import UserError


class AccountInventoryBookReport(models.AbstractModel):
    _name = "report.l10n_ve_full.report_inventory_book"
    _description = "Libro de Inventario"

    @api.model
    def _get_report_values(self, docids, data=None):
        if not docids:
            raise UserError("Se necesita generar el reporte desde el asistente del Libro de Inventario.")
        wizard = self.env["account.inventory.book.wizard"].browse(docids)
        if len(wizard) != 1:
            raise UserError("Solo puede generar el Libro de Inventario para un asistente a la vez.")

        domain = [
            "|",
            ("company_id", "=", wizard.company_id.id),
            ("company_id", "=", False),
            ("is_storable", "=", True),
        ]
        if wizard.category_ids:
            domain.append(("categ_id", "in", wizard.category_ids.ids))
        if wizard.product_ids:
            domain.append(("id", "in", wizard.product_ids.ids))

        lines = []
        for product in self.env["product.product"].search(domain):
            initial_qty, initial_value = self._net_movement(product, wizard.company_id, date_end=wizard.date_start, before=True)
            in_qty, in_value = self._net_movement(product, wizard.company_id, wizard.date_start, wizard.date_end, direction="in")
            out_qty, out_value = self._net_movement(product, wizard.company_id, wizard.date_start, wizard.date_end, direction="out")

            final_qty = initial_qty + in_qty - out_qty
            final_value = initial_value + in_value - out_value

            lines.append(
                {
                    "default_code": product.default_code or "",
                    "name": product.name,
                    "initial_qty": initial_qty,
                    "initial_unit_cost": (initial_value / initial_qty) if initial_qty else 0.0,
                    "initial_total": initial_value,
                    "in_qty": in_qty,
                    "in_unit_cost": (in_value / in_qty) if in_qty else 0.0,
                    "in_total": in_value,
                    "out_qty": out_qty,
                    "out_unit_cost": (out_value / out_qty) if out_qty else 0.0,
                    "out_total": out_value,
                    "final_qty": final_qty,
                    "final_unit_cost": (final_value / final_qty) if final_qty else 0.0,
                    "final_total": final_value,
                }
            )

        return {
            "data": wizard,
            "model": self,
            "company": wizard.company_id,
            "currency": wizard.company_id.currency_id,
            "lines": lines,
        }

    def _net_movement(self, product, company, date_end=None, date_start=None, before=False, direction=None):
        """Cantidad y valor netos de los movimientos de inventario (stock.move) validados de un
        producto, en el rango dado. `before=True` calcula todo lo anterior a `date_end` (saldo
        inicial); si no, se espera `date_start`/`date_end` para un período. `direction`
        ('in'/'out') filtra solo entradas o solo salidas — si no se da, se netea entradas menos
        salidas (usado para el saldo inicial)."""
        domain = [("product_id", "=", product.id), ("company_id", "=", company.id), ("state", "=", "done")]
        if before:
            domain.append(("date", "<", date_end))
        else:
            domain += [("date", ">=", date_start), ("date", "<=", date_end)]

        # is_valued no es un campo almacenado, no se puede usar en el dominio de búsqueda.
        moves = self.env["stock.move"].search(domain).filtered("is_valued")
        if direction == "in":
            moves = moves.filtered("is_in")
            return sum(moves.mapped("quantity")), sum(moves.mapped("value"))
        if direction == "out":
            moves = moves.filtered("is_out")
            return sum(moves.mapped("quantity")), sum(moves.mapped("value"))

        in_moves = moves.filtered("is_in")
        out_moves = moves.filtered("is_out")
        qty = sum(in_moves.mapped("quantity")) - sum(out_moves.mapped("quantity"))
        value = sum(in_moves.mapped("value")) - sum(out_moves.mapped("value"))
        return qty, value
