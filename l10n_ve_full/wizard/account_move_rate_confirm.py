from odoo import fields, models


class L10nVeRateConfirm(models.TransientModel):
    _name = "l10n_ve.rate.confirm"
    _description = "Confirmación de la tasa de cambio de una factura"

    move_id = fields.Many2one("account.move", string="Factura", readonly=True, required=True, ondelete="cascade")
    rate_text = fields.Char(string="Tasa que se usará", readonly=True)
    rate_date = fields.Date(string="Fecha de la última tasa", readonly=True)
    updated_on = fields.Datetime(string="Actualizada el", readonly=True)
    updated_by = fields.Char(string="Actualizada por", readonly=True)
    document_date = fields.Date(string="Fecha de la factura", readonly=True)
    total_text = fields.Char(string="Total de la factura", readonly=True)
    warning = fields.Text(string="Atención", readonly=True)

    def action_confirm(self):
        self.ensure_one()
        result = self.move_id.with_context(
            ve_rate_checked=True, validate_analytic=True, disable_abnormal_invoice_detection=False).action_post()
        # action_post puede devolver otra ventana de Odoo (montos o fechas inusuales): se muestra
        return result or {"type": "ir.actions.act_window_close"}
