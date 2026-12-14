from odoo import api, fields, models
from odoo.exceptions import UserError


def separador_cifra(valor):
    return "{:,.2f}".format(valor).replace(",", "@").replace(".", ",").replace("@", ".")


class AccountWhIvaList(models.TransientModel):
    _name = "account.wh.iva.list"
    _description = "Solicitud de reporte de retenciones de IVA"

    company = fields.Many2one("res.company", required=True, default=lambda self: self.env.company, readonly=True)
    start_date = fields.Date(string="Fecha de Inicio", required=True, default=fields.Date.context_today)
    end_date = fields.Date(string="Fecha Final", required=True, default=fields.Date.context_today)
    supplier = fields.Boolean(string="Proveedores", default=True)
    customer = fields.Boolean(string="Clientes")
    partner_id = fields.Many2one("res.partner", string="Socio")

    def generate_retention_iva_pdf(self):
        if not self.supplier and not self.customer:
            raise UserError("Debe seleccionar al menos Proveedores o Clientes.")
        return self.env.ref("l10n_ve_full.action_report_retention_iva").report_action(self)


class ReportRetentionIvaList(models.AbstractModel):
    _name = "report.l10n_ve_full.report_retention_iva_list"
    _description = "Detalle de Retenciones de IVA"

    @api.model
    def _get_report_values(self, docids, data=None):
        wizard = self.env["account.wh.iva.list"].browse(docids)
        date_start = wizard.start_date
        date_end = wizard.end_date
        company_id = wizard.company.id
        supplier = wizard.supplier
        customer = wizard.customer
        partner_id = wizard.partner_id.id

        move_types = []
        if supplier:
            move_types += ["in_invoice", "in_refund"]
        if customer:
            move_types += ["out_invoice", "out_refund"]

        domain = [
            ("company_id", "=", company_id),
            ("type", "in", move_types),
            ("state", "=", "done"),
            ("date_ret", ">=", date_start),
            ("date_ret", "<=", date_end),
        ]
        if partner_id:
            domain.append(("partner_id", "=", partner_id))

        vouchers = self.env["account.wh.iva"].search(domain)
        if not vouchers:
            raise UserError("No hay retenciones en estado Realizado para el período/filtro seleccionado.")

        docs = []
        total_amount = 0
        for voucher in vouchers:
            for line in voucher.wh_lines:
                total_amount += line.amount_tax_ret
                partner = line.invoice_id.partner_id
                if partner.company_type == "person":
                    if partner.rif:
                        documento = partner.rif
                    elif partner.nationality in ("V", "E"):
                        documento = str(partner.nationality) + str(partner.identification_id)
                    else:
                        documento = str(partner.identification_id)
                else:
                    documento = partner.rif

                docs.append(
                    {
                        "fecha": line.invoice_id.date.strftime("%d-%m-%Y") if line.invoice_id.date else "",
                        "documento": line.retention_id.number,
                        "proveedor": partner.name,
                        "rif": documento,
                        "factura": line.invoice_id.supplier_invoice_number or line.invoice_id.name,
                        "control": line.invoice_id.nro_ctrl,
                        "monto_suj_retencion": separador_cifra(line.base_ret),
                        "tasa_porc": line.wh_iva_rate,
                        "impuesto_retenido": separador_cifra(line.amount_tax_ret),
                    }
                )

        company = self.env["res.company"].browse(company_id)
        return {
            "doc_ids": docids,
            "doc_model": "account.wh.iva.list",
            "end_date": date_end,
            "start_date": date_start,
            "today": fields.Date.context_today(self),
            "company": company,
            "docs": docs,
            "total_amount": separador_cifra(total_amount),
        }
