from odoo import api, fields, models
from odoo.exceptions import UserError


class AccountWhIvaComprobanteReport(models.AbstractModel):
    _name = "report.l10n_ve_full.template_wh_vat"
    _description = "Comprobante de Retención de IVA"

    @api.model
    def _get_report_values(self, docids, data=None):
        if not docids:
            raise UserError("Se necesita seleccionar la retención a imprimir.")
        wh_iva = self.env["account.wh.iva"].browse(docids)
        if len(wh_iva) != 1:
            raise UserError("Solo puede seleccionar una retención de IVA a la vez.")
        if wh_iva.type not in ("in_invoice", "in_refund", "in_debit"):
            raise UserError("El comprobante de retención de IVA se genera solo para proveedores.")
        if wh_iva.state != "done":
            raise UserError("La retención de IVA debe estar Realizada para poder generar su comprobante.")

        base_exent = " "
        base_exent_amount = 0.0
        sum_base_general = sum_tax_general = 0.0
        sum_base_reducida = sum_tax_reducida = 0.0
        rate_general = rate_reducida = ""
        for line_tax in wh_iva.wh_lines.tax_line:
            if line_tax.alicuota == 0:
                base_exent_amount += line_tax.base
                base_exent = self.separador_cifra(base_exent_amount)
            elif line_tax.alicuota == 16:
                sum_base_general += line_tax.base
                sum_tax_general += line_tax.amount
                rate_general = "16 %"
            elif line_tax.alicuota == 8:
                sum_base_reducida += line_tax.base
                sum_tax_reducida += line_tax.amount
                rate_reducida = "8 %"

        invoice = wh_iva.wh_lines.invoice_id
        inv_nro_ctrl = invoice.nro_ctrl or ""
        inv_nro_fact = ""
        inv_refund = ""
        inv_debit = ""
        if invoice.move_type == "in_refund":
            inv_refund = invoice.supplier_invoice_number or ""
            inv_nro_fact = (invoice.invoice_reverse_purchase_id.supplier_invoice_number or "") if invoice.invoice_reverse_purchase_id else ""
        elif invoice.debit_origin_id:
            inv_debit = invoice.supplier_invoice_number or ""
            inv_nro_fact = invoice.debit_origin_id.supplier_invoice_number or ""

        partner_id = wh_iva.partner_id
        if partner_id.vat:
            document = partner_id.vat
        elif partner_id.company_type == "person" and partner_id.nationality in ("V", "E"):
            document = str(partner_id.nationality) + str(partner_id.identification_id)
        elif partner_id.company_type == "person":
            document = str(partner_id.identification_id)
        else:
            document = "N/A"

        company = wh_iva.company_id
        total_doc = invoice.currency_id._convert(invoice.amount_total, company.currency_id, company, invoice.date or fields.Date.context_today(self))

        return {
            "data": wh_iva,
            "model": self,
            "fecha_op": invoice.invoice_date,
            "rate_general": rate_general,
            "rate_reducida": rate_reducida,
            "inv_nro_ctrl": inv_nro_ctrl,
            "inv_nro_fact": inv_nro_fact,
            "inv_refund": inv_refund,
            "inv_debit": inv_debit,
            "document": document,
            "base_exent": base_exent,
            "total_doc": total_doc,
            "sum_base_general": self.separador_cifra(sum_base_general),
            "sum_tax_general": self.separador_cifra(sum_tax_general),
            "sum_base_reducida": self.separador_cifra(sum_base_reducida),
            "sum_tax_reducida": self.separador_cifra(sum_tax_reducida),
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
            + ((partner.country_id.name or ""))
        )

    def get_t_type(self, doc_type):
        if doc_type in ("in_debit", "out_debit", "in_refund", "out_refund"):
            return "02-COMP"
        if doc_type in ("in_invoice", "out_invoice"):
            return "01-REG"
        return ""
