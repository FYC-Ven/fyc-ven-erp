from odoo import fields, models


class AccountWhIslrXmlLine(models.Model):
    _name = "account.wh.islr.xml.line"
    _description = "Línea de retención de ISLR (cálculo y exportación XML SENIAT)"
    _rec_name = "partner_id"

    type = fields.Selection([("invoice", "Factura"), ("employee", "Nómina")], string="Tipo", default="invoice")
    concept_id = fields.Many2one("account.wh.islr.concept", string="Concepto", required=True, ondelete="cascade")
    partner_id = fields.Many2one("res.partner", string="Socio")
    partner_vat = fields.Char(string="RIF/Cédula")
    invoice_number = fields.Char(string="Número de Factura", default="0")
    control_number = fields.Char(string="Número de Control", default="NA")
    concept_code = fields.Char(string="Código de Concepto")
    base = fields.Float(string="Base Imponible")
    raw_base_ut = fields.Float(string="Base en UT")
    raw_tax_ut = fields.Float(string="Impuesto en UT")
    porcent_rete = fields.Float(string="% Retención")
    wh = fields.Float(string="Monto Retenido")
    sustract = fields.Float(string="Sustraendo")
    rate_id = fields.Many2one("account.wh.islr.rates", string="Tasa", domain="[('concept_id', '=', concept_id)]")
    islr_wh_doc_line_id = fields.Many2one("account.wh.islr.doc.line", string="Línea de Retención", ondelete="cascade")
    islr_wh_doc_inv_id = fields.Many2one("account.wh.islr.doc.invoices", string="Factura Retenida")
    account_invoice_id = fields.Many2one("account.move", string="Factura")
    account_invoice_line_id = fields.Many2one("account.move.line", string="Línea de Factura")
    date_ret = fields.Date(string="Fecha de Retención")
    islr_xml_wh_doc = fields.Many2one("account.wh.islr.xml", string="Documento XML de ISLR", ondelete="set null")
