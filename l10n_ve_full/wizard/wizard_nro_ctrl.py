from odoo import fields, models
from odoo.exceptions import UserError


class WizNroctrl(models.TransientModel):
    _name = "wiz.nroctrl"
    _description = "Wizard que cambia el número de control de la factura."

    name = fields.Char(string="Número de Control", required=True)
    sure = fields.Boolean(string="¿Estás seguro?")

    def set_noctrl(self):
        if not self.sure:
            raise UserError("Confirme que desea hacer esto marcando la casilla de opción")
        if self.env["account.move"].search_count([("nro_ctrl", "=", self.name)]):
            raise UserError("El número de control ya existe")
        active_ids = self._context.get("active_ids", [])
        self.env["account.move"].browse(active_ids).write({"nro_ctrl": self.name})
        return {}
