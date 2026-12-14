from odoo import api, fields, models
from odoo.exceptions import UserError


class AccountWhIslrComprobanteReport(models.AbstractModel):
    _name = "report.l10n_ve_full.template_wh_islr"
    _description = "Comprobante de Retención de ISLR"

    @api.model
    def _get_report_values(self, docids, data=None):
        if not docids:
            raise UserError("Se necesita seleccionar la retención a imprimir.")
        wh_islr = self.env["account.wh.islr.doc"].browse(docids)
        if len(wh_islr) != 1:
            raise UserError("Solo puede seleccionar una retención de ISLR a la vez.")
        if wh_islr.state != "done":
            raise UserError("La retención de ISLR debe estar Realizada para poder generar su comprobante.")
        if not wh_islr.date_ret:
            raise UserError("La retención no tiene fecha de retención.")

        partner_id = wh_islr.partner_id
        if partner_id.company_type == "person":
            if partner_id.rif:
                document = partner_id.rif
            elif partner_id.nationality in ("V", "E"):
                document = str(partner_id.nationality) + str(partner_id.identification_id)
            else:
                document = str(partner_id.identification_id)
        else:
            document = partner_id.rif

        invoice = wh_islr.invoice_ids.invoice_id
        company = wh_islr.company_id
        total_doc = invoice.currency_id._convert(invoice.amount_total, company.currency_id, company, invoice.date or fields.Date.context_today(self))

        return {
            "data": wh_islr,
            "model": self,
            "document": document,
            "period": self.get_period(wh_islr.date_ret),
            "total_doc": total_doc,
        }

    @staticmethod
    def separador_cifra(valor):
        return "{:,.2f}".format(valor).replace(",", "@").replace(".", ",").replace("@", ".")

    def get_period(self, date):
        if not date:
            return ""
        parts = str(date).split("-")
        return parts[1] + "/" + parts[0]

    def get_direction(self, partner):
        return (
            ((partner.street and partner.street + ", ") or "")
            + ((partner.street2 and partner.street2 + ", ") or "")
            + ((partner.city and partner.city + ", ") or "")
            + ((partner.state_id.name and partner.state_id.name + ", ") or "")
            + (partner.country_id.name or "")
        )
