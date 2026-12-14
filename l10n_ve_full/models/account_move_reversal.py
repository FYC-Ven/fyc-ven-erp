from odoo import fields, models


class AccountMoveReversal(models.TransientModel):
    _inherit = "account.move.reversal"

    nro_ctrl = fields.Char(
        "Número de Control",
        help="Número utilizado para gestionar facturas preimpresas; requerido por ley para declarar informes fiscales correctamente.",
    )
    supplier_invoice_number = fields.Char(string="Número de factura del proveedor")

    def _prepare_default_reversal(self, move):
        """Agrega nuestros dos campos propios a los valores por defecto de la factura revertida,
        sin reimplementar el resto de reverse_moves() (que ya cambió de firma entre versiones de
        Odoo y quedó desactualizado)."""
        values = super()._prepare_default_reversal(move)
        values["nro_ctrl"] = self.nro_ctrl
        values["supplier_invoice_number"] = self.supplier_invoice_number
        return values

    def reverse_moves(self, is_modify=False):
        action = super().reverse_moves(is_modify=is_modify)
        for move in self.new_move_ids:
            if move.state != "draft":
                move.already_posted_iva()
        return action
