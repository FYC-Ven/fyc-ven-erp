from odoo import api, fields, models


class AccountUtWizard(models.TransientModel):
    _name = "account.ut.wizard"
    _description = "Actualizar Unidad Tributaria"

    current_name = fields.Char(string="Referencia vigente", readonly=True)
    current_date = fields.Date(string="Vigente desde (actual)", readonly=True)
    current_amount = fields.Float(string="Monto vigente (Bs)", readonly=True)

    name = fields.Char(string="Número de referencia", required=True)
    date = fields.Date(string="Vigente desde", required=True, default=fields.Date.context_today)
    amount = fields.Float(string="Nuevo monto (Bs)", required=True)

    @api.model
    def default_get(self, fields_list):
        res = super().default_get(fields_list)
        ut_obj = self.env["account.ut"]
        current = ut_obj.search([], order="date desc", limit=1)
        res["current_name"] = current.name
        res["current_date"] = current.date
        res["current_amount"] = current.amount
        res["name"] = "UT %s" % fields.Date.context_today(self).year
        return res

    def action_update(self):
        self.ensure_one()
        self.env["account.ut"].create(
            {
                "name": self.name,
                "date": self.date,
                "amount": self.amount,
            }
        )
        return {
            "type": "ir.actions.act_window",
            "res_model": "account.ut",
            "view_mode": "list,form",
            "name": "Unidad tributaria",
        }
