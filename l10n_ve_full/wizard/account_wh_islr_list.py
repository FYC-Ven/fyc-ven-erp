import base64
import io

import xlsxwriter
from odoo import api, fields, models
from odoo.exceptions import UserError


def separador_cifra(valor):
    return "{:,.2f}".format(valor).replace(",", "@").replace(".", ",").replace("@", ".")


def get_document(partner):
    """Documento de identidad a mostrar: RIF si es persona jurídica, nacionalidad+cédula (o solo
    cédula) si es persona natural."""
    if partner.company_type == "person":
        if partner.rif:
            return partner.rif
        if partner.nationality in ("V", "E"):
            return "%s%s" % (partner.nationality, partner.identification_id or "")
        return partner.identification_id or ""
    return partner.rif or ""


def get_concept_code(line):
    rate = line.concept_id.rate_ids.filtered(lambda r: r.wh_perc == line.retencion_islr)
    return rate[:1].code or ""


class AccountWhIslrList(models.TransientModel):
    _name = "account.wh.islr.list"
    _description = "Solicitud de Reporte de ISLR"

    company = fields.Many2one("res.company", string="Compañía", required=True, default=lambda self: self.env.company, readonly=True)
    start_date = fields.Date(string="Fecha de Inicio", required=True, default=fields.Date.context_today)
    end_date = fields.Date(string="Fecha Final", required=True, default=fields.Date.context_today)
    supplier = fields.Boolean(string="Proveedores")
    customer = fields.Boolean(string="Clientes")
    partner_id = fields.Many2one("res.partner", string="Proveedor (opcional)")
    clientes = fields.Many2one("res.partner", string="Cliente (opcional)")
    todos = fields.Boolean(string="Todos los Conceptos", default=True)
    concept = fields.Many2many("account.wh.islr.concept", string="Conceptos")

    def _get_doc_lines(self):
        self.ensure_one()
        if not self.supplier and not self.customer:
            raise UserError("Debe seleccionar al menos Proveedores o Clientes.")

        move_types = []
        if self.supplier:
            move_types.append("in_invoice")
        if self.customer:
            move_types.append("out_invoice")

        domain = [
            ("islr_wh_doc_id.company_id", "=", self.company.id),
            ("islr_wh_doc_id.type", "in", move_types),
            ("islr_wh_doc_id.state", "=", "done"),
            ("islr_wh_doc_id.date_ret", ">=", self.start_date),
            ("islr_wh_doc_id.date_ret", "<=", self.end_date),
        ]
        if not self.todos and self.concept:
            domain.append(("concept_id", "in", self.concept.ids))
        if self.supplier and self.partner_id:
            domain.append(("islr_wh_doc_id.partner_id", "=", self.partner_id.id))
        if self.customer and self.clientes:
            domain.append(("islr_wh_doc_id.partner_id", "=", self.clientes.id))

        lines = self.env["account.wh.islr.doc.line"].search(domain)
        if not lines:
            raise UserError("No hay retenciones en estado Realizado para los filtros seleccionados.")
        return lines

    def generate_retention_islr_pdf(self):
        return self.env.ref("l10n_ve_full.action_report_retention_islr").report_action(self)

    def generate_retention_islr_xls(self):
        self.ensure_one()
        lines = self._get_doc_lines()

        fp = io.BytesIO()
        workbook = xlsxwriter.Workbook(fp, {"in_memory": True})
        sheet = workbook.add_worksheet("Retenciones ISLR")

        bold = workbook.add_format({"bold": True})
        money = workbook.add_format({"num_format": "#,##0.00", "align": "right"})
        header = [
            "Fecha",
            "Documento Ident/RIF",
            "Proveedor",
            "Factura",
            "Control",
            "Concepto",
            "Código Concepto",
            "Monto Sujeto a Retención",
            "Tasa %",
            "Impuesto Retenido",
        ]
        for col, title in enumerate(header):
            sheet.write(0, col, title, bold)

        row = 1
        total = 0.0
        for line in lines:
            invoice = line.invoice_id
            partner = invoice.partner_id
            sheet.write(row, 0, invoice.date.strftime("%d-%m-%Y") if invoice.date else "")
            sheet.write(row, 1, get_document(partner))
            sheet.write(row, 2, partner.name)
            sheet.write(row, 3, invoice.supplier_invoice_number or "")
            sheet.write(row, 4, invoice.nro_ctrl or "")
            sheet.write(row, 5, line.concept_id.display_name)
            sheet.write(row, 6, get_concept_code(line))
            sheet.write(row, 7, line.base_amount, money)
            sheet.write(row, 8, line.retencion_islr)
            sheet.write(row, 9, line.amount, money)
            total += line.amount
            row += 1

        sheet.write(row + 1, 8, "TOTAL IMPUESTO RETENIDO", bold)
        sheet.write(row + 1, 9, total, money)
        sheet.set_column(0, 9, 18)
        workbook.close()

        attachment = self.env["ir.attachment"].create(
            {
                "name": "Detalle_De_Ret_ISLR.xlsx",
                "type": "binary",
                "datas": base64.encodebytes(fp.getvalue()),
                "res_model": self._name,
                "res_id": self.id,
            }
        )
        return {
            "type": "ir.actions.act_url",
            "url": "/web/content/%s?download=true" % attachment.id,
            "target": "self",
        }


class ReportRetentionIslr(models.AbstractModel):
    _name = "report.l10n_ve_full.report_retention_islr1"
    _description = "Detalle de Retenciones de ISLR"

    @api.model
    def _get_report_values(self, docids, data=None):
        wizard = self.env["account.wh.islr.list"].browse(docids)
        lines = wizard._get_doc_lines()

        docs = []
        total_amount = 0.0
        for line in lines:
            invoice = line.invoice_id
            partner = invoice.partner_id
            total_amount += line.amount
            docs.append(
                {
                    "fecha": invoice.date.strftime("%d-%m-%Y") if invoice.date else "",
                    "proveedor": partner.name,
                    "rif": get_document(partner),
                    "factura": invoice.supplier_invoice_number or "",
                    "control": invoice.nro_ctrl or "",
                    "name": line.concept_id.display_name,
                    "cod_concepto": get_concept_code(line),
                    "monto_suj_retencion": separador_cifra(line.base_amount),
                    "tasa_porc": line.retencion_islr,
                    "sustraendo": separador_cifra(line.subtract),
                    "impusto_retenido": separador_cifra(line.amount),
                }
            )

        return {
            "doc_ids": docids,
            "doc_model": "account.wh.islr.list",
            "end_date": wizard.end_date,
            "start_date": wizard.start_date,
            "today": fields.Date.context_today(self),
            "company": wizard.company,
            "docs": docs,
            "total_amount": separador_cifra(total_amount),
        }
