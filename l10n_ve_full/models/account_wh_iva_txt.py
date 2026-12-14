import base64
import logging
import time

from odoo import _, api, fields, models
from odoo.exceptions import UserError

_logger = logging.getLogger(__name__)


class AccountWhIvaTxt(models.Model):
    _name = "account.wh.iva.txt"
    _description = "TXT de retenciones de IVA (SENIAT)"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _check_company_auto = True

    name = fields.Char(
        string="Descripción",
        required=True,
        default=lambda self: "Retención IVA " + time.strftime("%m/%Y"),
    )
    company_id = fields.Many2one(
        "res.company", string="Compañía", required=True, readonly=True, default=lambda self: self.env.company
    )
    state = fields.Selection(
        [("draft", "Borrador"), ("confirmed", "Confirmado"), ("done", "Realizado"), ("cancel", "Cancelado")],
        string="Estado",
        readonly=True,
        default="draft",
    )
    period_id = fields.Date(string="Periodo")
    type = fields.Boolean(string="Retención de Proveedores?", required=True, default=True)
    date_start = fields.Date(string="Fecha de Inicio", required=True)
    date_end = fields.Date(string="Fecha Fin", required=True)
    txt_ids = fields.One2many("account.wh.iva.txt.line", "txt_id", string="Líneas TXT")
    amount_total_ret = fields.Float(string="Monto Total Retenido")
    amount_total_base = fields.Float(string="Total de la Base Imponible")
    txt_name = fields.Char(string="Nombre Archivo")
    txt_file = fields.Binary(string="Descargar TXT")

    def action_anular(self):
        """Devuelve el documento a Borrador."""
        self.write({"state": "draft", "txt_file": False, "txt_name": False})
        return True

    def check_txt_ids(self):
        """Verifica que el documento tenga líneas para procesar."""
        for txt in self:
            if not txt.txt_ids:
                raise UserError("Valores faltantes! Faltan líneas TXT de IVA.")
        return True

    def action_confirm(self):
        """Confirma el documento."""
        for txt in self:
            same_period = self.search(
                [
                    ("date_start", "=", txt.date_start),
                    ("date_end", "=", txt.date_end),
                    ("state", "!=", "draft"),
                    ("company_id", "=", txt.company_id.id),
                    ("id", "!=", txt.id),
                ]
            )
            if same_period:
                raise UserError("Procedimiento inválido! Ya existe un documento TXT con el mismo período.")
            txt.check_txt_ids()
            txt.write({"state": "confirmed"})
        return True

    def action_generate_lines_txt(self):
        """Limpia y regenera las líneas del TXT a partir de las retenciones ya realizadas del período."""
        rp_obj = self.env["res.partner"]
        voucher_obj = self.env["account.wh.iva"]
        txt_line_obj = self.env["account.wh.iva.txt.line"]
        for txt in self:
            txt.txt_ids.unlink()

            move_types = ["in_invoice", "in_refund", "in_debit"] if txt.type else ["out_invoice", "out_refund", "out_debit"]
            vouchers = voucher_obj.search(
                [
                    ("date_ret", ">=", txt.date_start),
                    ("date_ret", "<=", txt.date_end),
                    ("state", "=", "done"),
                    ("type", "in", move_types),
                    ("company_id", "=", txt.company_id.id),
                ]
            )

            amount_amount = 0
            base_base = 0
            for voucher in vouchers:
                amount_total = 0
                base_total = 0
                total_base_exempt = 0
                acc_part_id = rp_obj._find_accounting_partner(voucher.partner_id)
                voucher_line_name = None
                voucher_invoice_id = None
                sign = -1 if voucher.type in ("in_refund", "out_refund") else 1

                for voucher_lines in voucher.wh_lines.tax_line:
                    voucher_invoice_id = voucher_lines.wh_vat_line_id.invoice_id.id
                    if voucher_lines.alicuota == 0:
                        total_base_exempt += sign * voucher_lines.base
                        base_base += sign * voucher_lines.base
                    elif voucher_lines.alicuota in (8, 16, 31):
                        amount_total += sign * voucher_lines.amount_ret
                        amount_amount += sign * voucher_lines.amount_ret
                        base_base += sign * voucher_lines.base
                        base_total += sign * voucher_lines.base
                        voucher_line_name = voucher_lines.name

                txt_line_obj.create(
                    {
                        "partner_id": acc_part_id.id,
                        "voucher_id": voucher.id,
                        "invoice_id": voucher_invoice_id,
                        "txt_id": txt.id,
                        "untaxed": base_total,
                        "amount_withheld": amount_total,
                        "amount_sdcf": total_base_exempt,
                        "tax_wh_iva_id": voucher_line_name or " ",
                    }
                )

            txt.update({"amount_total_ret": amount_amount, "amount_total_base": base_base})
        return True

    @api.model
    def get_buyer_vendor(self, txt, txt_line):
        """Devuelve el RIF del comprador y del vendedor de la factura."""
        vat_company = txt.company_id.partner_id.rif
        vat_partner = txt_line.partner_id.rif
        if not vat_partner:
            nationality = txt_line.partner_id.nationality
            cedula = txt_line.partner_id.identification_id
            if nationality and cedula:
                vat_partner = str(nationality) + str(cedula) if nationality in ("V", "E") else str(cedula)
        if txt_line.invoice_id.move_type in ("out_invoice", "out_refund"):
            vendor, buyer = vat_company, vat_partner
        else:
            vendor, buyer = vat_partner, vat_company
        return vendor, buyer

    @api.model
    def get_document_affected(self, txt_line):
        """Devuelve el número del documento afectado (para notas de crédito/débito)."""
        if txt_line.invoice_id.move_type in ("out_refund", "in_refund") and txt_line.invoice_id.invoice_reverse_purchase_id:
            return txt_line.invoice_id.invoice_reverse_purchase_id.supplier_invoice_number
        return "0"

    @api.model
    def get_number(self, number, inv_type, max_size):
        """Extrae los dígitos/alfanuméricos relevantes del número de documento, hasta `max_size`."""
        if not number:
            return "0"
        result = ""
        for char in number:
            if inv_type == "vou_number" and not char.isdigit():
                continue
            if not char.isalnum():
                continue
            if len(result) < max_size:
                result = char + result
        return result[::-1].strip()

    @api.model
    def get_document_number(self, txt_line, inv_type):
        """Devuelve el número/referencia de la factura para la línea TXT."""
        if txt_line.invoice_id.move_type in ("in_invoice", "in_refund"):
            if not txt_line.invoice_id.supplier_invoice_number:
                raise UserError("Acción inválida! No se puede generar el TXT porque la factura no tiene número de proveedor.")
            return self.get_number(txt_line.invoice_id.supplier_invoice_number.strip(), inv_type, 20)
        if txt_line.invoice_id.number:
            return self.get_number(txt_line.invoice_id.number.strip(), inv_type, 20)
        return "0"

    @api.model
    def get_type_document(self, txt_line):
        """Devuelve el código de tipo de documento requerido por el SENIAT."""
        invoice = txt_line.invoice_id
        partner = invoice.partner_id
        if invoice.move_type in ("out_debit", "in_debit") and invoice.name:
            return "02"
        if invoice.move_type == "in_invoice" and invoice.debit_origin_id:
            return "02"
        if partner.company_type == "company" and partner.people_type_company == "pjnd":
            return "05"
        if invoice.move_type in ("out_invoice", "in_invoice") and partner.people_type_company != "pjnd":
            return "01"
        return "03"

    @api.model
    def get_amount_line(self, txt_line, amount_exempt):
        """Calcula el monto total de la línea, incluyendo el monto exento cuando aplica."""
        alic_porc = 0
        tax = self.env["account.tax"].search([("name", "=", txt_line.tax_wh_iva_id)], limit=1)
        if tax:
            alic_porc = tax.amount
        exempt = amount_exempt if alic_porc == 0 else 0
        total = txt_line.untaxed + txt_line.amount_withheld + exempt
        return total, exempt

    @api.model
    def get_amount_exempt_document(self, txt_line):
        """Devuelve la base exenta/sin derecho a crédito fiscal, y la base restante."""
        exempt = 0
        amount_doc = 0
        for tax_line in txt_line.voucher_id.wh_lines.tax_line:
            if "Exento" in (tax_line.name or "") or (tax_line.base and not tax_line.amount):
                exempt += tax_line.base
            else:
                amount_doc += tax_line.base
        return exempt, amount_doc

    @api.model
    def get_alicuota(self, txt_line):
        """Devuelve la alícuota del impuesto retenido en la línea."""
        tax = self.env["account.tax"].search([("name", "=", txt_line.tax_wh_iva_id)], limit=1)
        return int(tax.amount) if tax else 0

    def get_period(self, date):
        parts = str(date).split("-")
        return parts[0] + parts[1]

    def generate_txt(self):
        """Genera el contenido del archivo TXT del documento."""
        txt_string = ""
        for txt in self:
            expediente = "0"
            for txt_line in txt.txt_ids:
                invoice = txt_line.invoice_id
                vendor, buyer = self.get_buyer_vendor(txt, txt_line)
                if invoice.move_type in ("out_invoice", "out_refund"):
                    vendor = (vendor or "").replace("-", "")
                    if txt_line.partner_id.company_type != "person":
                        buyer = (buyer or "").replace("-", "")
                else:
                    buyer = (buyer or " ").replace("-", "") or " "
                    vendor = (vendor or "").replace("-", "")

                period = self.get_period(txt.date_start)
                operation_type = "V" if invoice.move_type in ("out_invoice", "out_refund") else "C"
                document_type = self.get_type_document(txt_line)
                document_number = self.get_document_number(txt_line, "inv_number")
                control_number = self.get_number(invoice.nro_ctrl, "inv_ctrl", 20)
                document_affected = (self.get_document_affected(txt_line) or "0").replace("-", "")
                voucher_number = self.get_number(txt_line.voucher_id.number, "vou_number", 14)
                amount_exempt, amount_untaxed = self.get_amount_exempt_document(txt_line)
                alicuota = float(self.get_alicuota(txt_line))
                amount_total, amount_exempt = self.get_amount_line(txt_line, amount_exempt)

                if txt_line.voucher_id == invoice.wh_iva_id:
                    amount_total2 = round(invoice.amount_total, 2)
                    amount_untaxed = txt_line.untaxed
                else:
                    amount_total2 = round(amount_total, 2)

                amount_withheld2 = round(txt_line.amount_withheld, 2)
                amount_exempt2 = round(txt_line.amount_sdcf, 2)
                if document_type == "05":
                    expediente = str(invoice.nro_expediente_impor)

                value1 = round(abs(amount_withheld2), 2)
                value2 = round(abs(amount_untaxed), 2)

                txt_string += (
                    buyer + "\t" + period + "\t" + str(invoice.date) + "\t" + operation_type + "\t"
                    + document_type + "\t" + vendor + "\t" + document_number + "\t" + control_number + "\t"
                    + self.formato_cifras(amount_total2) + "\t"
                    + self.formato_cifras(value2 if document_type != "03" else round(abs(txt_line.untaxed), 2)) + "\t"
                    + self.formato_cifras(value1) + "\t" + document_affected + "\t" + voucher_number + "\t"
                    + self.formato_cifras(amount_exempt2) + "\t" + self.formato_cifras(alicuota) + "\t"
                    + expediente + "\n"
                )
        return txt_string

    def _write_attachment(self, content):
        """Codifica el TXT generado y lo guarda como adjunto del documento."""
        name = "IVA_" + time.strftime("%Y_%m_%d_%H%M%S") + ".txt"
        self.write({"txt_name": name, "txt_file": base64.encodebytes(content.encode("utf-8"))})
        self.message_post(body=_("Archivo TXT %s generado.") % name)

    def action_done(self):
        """Genera el archivo TXT y marca el documento como Realizado."""
        for txt in self:
            txt._write_attachment(txt.generate_txt())
            txt.write({"state": "done"})
        return True

    @staticmethod
    def formato_cifras(monto):
        return "{:.2f}".format(monto)


class AccountWhIvaTxtLine(models.Model):
    _name = "account.wh.iva.txt.line"
    _description = "Línea del TXT de retenciones de IVA (SENIAT)"
    _rec_name = "partner_id"

    partner_id = fields.Many2one("res.partner", string="Comprador/Vendedor", readonly=True)
    invoice_id = fields.Many2one("account.move", string="Factura/ND/NC", readonly=True)
    voucher_id = fields.Many2one("account.wh.iva", string="Impuesto de Retención", readonly=True)
    amount_withheld = fields.Float(string="Cantidad Retenida", readonly=True)
    amount_sdcf = fields.Float(string="Monto SDCF", readonly=True)
    untaxed = fields.Float(string="Base de la Retención", readonly=True)
    txt_id = fields.Many2one("account.wh.iva.txt", string="Documento TXT IVA", readonly=True, ondelete="cascade")
    tax_wh_iva_id = fields.Char(string="Impuesto de Retención de IVA", readonly=True)
